"""Unit tests for .github/scripts/lp-cleanup.py (W-29 D14-D19). No network, no launchpadlib:
a fake Launchpad with only the fields the real API has. LP_CLEANUP=<path> tests a mutated copy."""
import datetime
import importlib.util
import os
import sys
import unittest
from types import SimpleNamespace

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.environ.get("LP_CLEANUP") or os.path.join(HERE, "..", ".github", "scripts", "lp-cleanup.py")
_spec = importlib.util.spec_from_file_location("lp_cleanup", PATH)
lpc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lpc)

API = "https://api.launchpad.net/devel"
ME = "ci-owner"
PROJ = f"{ME}-craft-remote-build"
HEX = "0123456789abcdef0123456789abcdef"
NAME = f"snapcraft-frigate-{HEX}"
PATH_OK = f"~{ME}/{PROJ}/+git/{NAME}"
NOW = datetime.datetime(2026, 12, 8, 12, 0, tzinfo=datetime.timezone.utc)
OLD = NOW - datetime.timedelta(hours=48)
YOUNG = NOW - datetime.timedelta(hours=2)
FINAL_STATES = ["Successfully built", "Failed to build"]
BUSY_STATES = ["Currently building", "Needs building", "Uploading build", "Gathering build output", "Cancelling build", "Dependency wait"]


class FakeHTTPError(Exception):
    """Like lazr.restfulclient's HTTPError: .response.status and a body in .content."""
    def __init__(self, status, body="SECRET-BODY"):
        super().__init__(f"HTTP Error {status}: {body}")
        self.response = SimpleNamespace(status=status)
        self.content = body


class Obj:
    """A recipe ("snap") or a git repository ("git"), with the real API's fields only."""
    def __init__(self, lp, kind, name, owner=ME, project=PROJ, created=OLD, builds=FINAL_STATES,
                 repo_link=None, fail=None, sticky=False):
        self._lp, self._kind, self._fail, self._sticky = lp, kind, fail, sticky
        self.self_link = f"{API}/~{owner}/{project}/+{kind}/{name}"
        self.name, self.date_created, self.owner_link = name, created, f"{API}/~{owner}"
        if kind == "snap":
            self.git_repository_link = repo_link or f"{API}/~{owner}/{project}/+git/{name}"
            self.git_repository_url, self.git_ref_link, self.git_path = None, None, "refs/heads/main"
            self.builds = [SimpleNamespace(buildstate=s) for s in builds]

    def lp_delete(self):
        self._lp.calls.append(("delete", self._kind, self.name))
        if self._fail:
            raise FakeHTTPError(self._fail)
        if not self._sticky:
            self._lp.store(self._kind).remove(self)


class FakeLP:
    """Paged listings read one page at a time from the live store (a delete while paging shifts
    the pages still to come, as offsets do); each page read is recorded as ("page", kind, pass, i)."""
    def __init__(self, page_size=2):
        self.me = SimpleNamespace(name=ME, self_link=f"{API}/~{ME}")
        self.calls, self.recipes, self.repos = [], [], []
        self.page_size, self.passes = page_size, {}
        self.repeat, self.hidden_in_pass = set(), {}
        self.get_error = None
        self.snaps = SimpleNamespace(getByName=self._get_recipe, findByOwner=lambda owner: self._paged("snap"))
        self.git_repositories = SimpleNamespace(getByPath=self._get_repo, getRepositories=lambda target: self._paged("git"))
        self.projects = {PROJ: SimpleNamespace(name=PROJ, self_link=f"{API}/{PROJ}")}

    def store(self, kind):
        return self.recipes if kind == "snap" else self.repos

    def recipe(self, name=NAME, **kw):
        o = Obj(self, "snap", name, **kw); self.recipes.append(o); return o

    def repo(self, name=NAME, **kw):
        o = Obj(self, "git", name, **kw); self.repos.append(o); return o

    def _get_recipe(self, owner, name):
        if self.get_error:
            raise self.get_error
        for r in self.recipes:
            if r.name == name and r.owner_link == owner.self_link:
                return r
        raise FakeHTTPError(404)

    def _get_repo(self, path):
        for g in self.repos:
            if g.self_link == f"{API}/{path}":
                return g
        return None

    def load(self, link):
        for o in self.recipes + self.repos:
            if o.self_link == link:
                return o
        raise FakeHTTPError(404)

    def _paged(self, kind):
        p = self.passes[kind] = self.passes.get(kind, 0) + 1
        hidden = self.hidden_in_pass.get((kind, p), set())
        def gen():
            i = 0
            while True:
                items = [o for o in self.store(kind) if o.name not in hidden]
                page = items[i * self.page_size:(i + 1) * self.page_size]
                if not page:
                    return
                self.calls.append(("page", kind, p, i))
                yield from page
                if i == 1:
                    yield from [o for o in items if o.name in self.repeat]   # listed a second time
                i += 1
        return gen()

    def deletes(self):
        return [c[1:] for c in self.calls if c[0] == "delete"]


def run_main(argv, lp=None, login_error=None):
    lines = []
    def login(credentials, cache_dir):
        if login_error:
            raise login_error
        return lp
    rc = lpc.main(argv, login=login, now=NOW, out=lines.append)
    return rc, lines


def attempt_argv(path=PATH_OK, snap="frigate"):
    return ["attempt", "--path", path, "--snap-name", snap, "--credentials", "/nonexistent/creds", "--cache-dir", "/nonexistent/cache"]


class Attempt(unittest.TestCase):
    def test_deletes_recipe_then_repository(self):
        lp = FakeLP(); lp.recipe(); lp.repo()
        self.assertEqual(lpc.attempt(lp, PATH_OK, "frigate"), "deleted")
        self.assertEqual(lp.deletes(), [("snap", NAME), ("git", NAME)])

    def test_refusals_delete_nothing(self):
        other_hex = f"snapcraft-other-{HEX}"
        cases = {
            f"~someone/someone-craft-remote-build/+git/{NAME}": "refused owner",
            f"~{ME}/elsewhere/+git/{NAME}": "refused project",
            f"~{ME}/{PROJ}/+git/{NAME}0": "refused name",
            f"~{ME}/{PROJ}/+git/{NAME}-extra": "refused name",
            f"~{ME}/{PROJ}/+git/snapcraft-frigate-0123": "refused name",
            f"~{ME}/{PROJ}/+git/{other_hex}": "refused name",
        }
        for path, want in cases.items():
            with self.subTest(path=path):
                lp = FakeLP(); lp.recipe(); lp.repo()
                self.assertEqual(lpc.attempt(lp, path, "frigate"), want)
                self.assertEqual(lp.deletes(), [])

    def test_refuses_a_recipe_linked_to_another_repository(self):
        lp = FakeLP(); lp.recipe(repo_link=f"{API}/~{ME}/{PROJ}/+git/snapcraft-frigate-{'f' * 32}"); lp.repo()
        self.assertEqual(lpc.attempt(lp, PATH_OK, "frigate"), "refused link")
        self.assertEqual(lp.deletes(), [])

    def test_refuses_a_recipe_whose_self_link_names_another_project(self):
        lp = FakeLP(); lp.recipe(project="elsewhere", repo_link=f"{API}/~{ME}/{PROJ}/+git/{NAME}"); lp.repo()
        self.assertEqual(lpc.attempt(lp, PATH_OK, "frigate"), "refused project")
        self.assertEqual(lp.deletes(), [])

    def test_refuses_another_project_even_with_no_recipe(self):
        # Only the repository exists, so no recipe cross-check can catch the project: H2 alone must.
        lp = FakeLP(); lp.repo(project="elsewhere")
        self.assertEqual(lpc.attempt(lp, f"~{ME}/elsewhere/+git/{NAME}", "frigate"), "refused project")
        self.assertEqual(lp.deletes(), [])

    def test_nothing_deleted_while_a_build_is_not_final(self):
        for state in BUSY_STATES:
            with self.subTest(state=state):
                lp = FakeLP(); lp.recipe(builds=["Successfully built", state]); lp.repo()
                self.assertEqual(lpc.attempt(lp, PATH_OK, "frigate"), f"busy {state}")
                self.assertEqual(lp.deletes(), [])

    def test_already_gone(self):
        lp = FakeLP()
        self.assertEqual(lpc.attempt(lp, PATH_OK, "frigate"), "gone")

    def test_recipe_gone_repository_left_is_deleted(self):
        lp = FakeLP(); lp.repo()
        self.assertEqual(lpc.attempt(lp, PATH_OK, "frigate"), "deleted")
        self.assertEqual(lp.deletes(), [("git", NAME)])

    def test_http_error_prints_its_status_and_no_body(self):
        lp = FakeLP(); lp.recipe(); lp.repo(); lp.get_error = FakeHTTPError(500)
        rc, lines = run_main(attempt_argv(), lp)
        self.assertEqual((rc, lines), (0, ["error http 500"]))

    def test_other_error_prints_its_class_only(self):
        lp = FakeLP(); lp.recipe(); lp.repo(); lp.get_error = ValueError("SECRET-BODY")
        rc, lines = run_main(attempt_argv(), lp)
        self.assertEqual((rc, lines), (0, ["error ValueError"]))

    def test_me_that_fails_prints_a_fixed_line(self):
        for exc, want in ((FakeHTTPError(503, "SECRET-BODY"), "error http 503"), (TimeoutError("SECRET-BODY"), "error TimeoutError")):
            with self.subTest(want=want):
                lp = FakeLP(); lp.recipe(); lp.repo()
                type(lp).me = property(lambda self, e=exc: (_ for _ in ()).throw(e))
                try:
                    rc, lines = run_main(attempt_argv(), lp)
                finally:
                    del type(lp).me
                self.assertEqual((rc, lines), (0, [want]))
                self.assertFalse(any("SECRET-BODY" in line for line in lines))
                self.assertEqual(lp.deletes(), [])

    def test_no_launchpadlib(self):
        rc, lines = run_main(attempt_argv(), login_error=ImportError("No module named 'launchpadlib'"))
        self.assertEqual((rc, lines), (3, ["nolib"]))

    def test_login_failure_prints_a_fixed_line(self):
        rc, lines = run_main(attempt_argv(), login_error=FakeHTTPError(401, "SECRET-BODY"))
        self.assertEqual((rc, lines), (0, ["error http 401"]))

    def test_main_prints_one_line_and_never_the_owner(self):
        lp = FakeLP(); lp.recipe(); lp.repo()
        rc, lines = run_main(attempt_argv(), lp)
        self.assertEqual((rc, lines), (0, ["deleted"]))
        self.assertFalse(any(ME in line for line in lines))


N = {c: f"snapcraft-frigate-{c * 32}" for c in "abcdef0123456789"}


def sweep_argv(delete=False, hours="24"):
    return (["sweep", "--snap-name", "frigate", "--min-age-hours", hours, "--credentials", "/nonexistent/creds",
             "--cache-dir", "/nonexistent/cache"] + (["--delete"] if delete else []))


def candidates(lines):
    return [l.split(" created")[0] for l in lines if l.startswith("candidate ")]


class Sweep(unittest.TestCase):
    def test_dry_run_lists_only_old_final_own_frigate_objects_and_deletes_nothing(self):
        lp = FakeLP()
        lp.recipe(N["a"]); lp.repo(N["a"])                                        # the one candidate pair
        lp.recipe(N["b"], created=YOUNG); lp.repo(N["b"], created=YOUNG)          # younger than 24 h
        lp.recipe(f"snapcraft-other-{HEX}"); lp.repo(f"snapcraft-other-{HEX}")    # another snap's
        lp.recipe(N["c"], project="elsewhere")                                    # another project's
        lp.recipe(N["d"], builds=["Currently building"]); lp.repo(N["d"])         # busy: it and its repository stay
        lp.repo(N["e"], owner="someone", project="someone-craft-remote-build")    # someone else's
        rc, lines = run_main(sweep_argv(), lp)
        self.assertEqual(rc, 0)
        self.assertEqual(lp.deletes(), [])
        self.assertEqual(candidates(lines), [f"candidate recipe {N['a']}", f"candidate repository {N['a']}"])
        self.assertIn("totals: 1 recipes, 1 repositories (dry run, nothing deleted)", lines)
        self.assertFalse(any(ME in l or "someone" in l or API in l for l in lines))

    def test_delete_recipes_first_then_repositories_and_go_on_after_a_failure(self):
        lp = FakeLP()
        lp.recipe(N["a"], fail=500); lp.repo(N["a"])
        lp.recipe(N["b"]); lp.repo(N["b"])
        lp.recipe(N["c"]); lp.repo(N["c"])
        rc, lines = run_main(sweep_argv(delete=True), lp)
        self.assertEqual(rc, 0)
        self.assertEqual(lp.deletes()[:5], [("snap", N["a"]), ("snap", N["b"]), ("snap", N["c"]),
                                            ("git", N["b"]), ("git", N["c"])])
        self.assertNotIn(("git", N["a"]), lp.deletes())          # its recipe is still there
        self.assertIn(f"::warning::recipe {N['a']}: error http 500", lines)
        self.assertEqual(lp.deletes().count(("snap", N["a"])), 5)  # one try per round, at most 5 rounds

    def test_an_entry_listed_twice_is_one_candidate(self):
        lp = FakeLP()
        for c in "abc":
            lp.recipe(N[c]); lp.repo(N[c])
        lp.repeat = {N["a"]}
        rc, lines = run_main(sweep_argv(), lp)
        self.assertEqual(candidates(lines).count(f"candidate recipe {N['a']}"), 1)
        self.assertEqual(candidates(lines).count(f"candidate repository {N['a']}"), 1)

    def test_an_entry_missing_from_the_first_pass_is_still_listed(self):
        lp = FakeLP()
        for c in "abc":
            lp.recipe(N[c]); lp.repo(N[c])
        lp.hidden_in_pass = {("snap", 1): {N["b"]}, ("git", 1): {N["b"]}}
        rc, lines = run_main(sweep_argv(), lp)
        self.assertIn(f"candidate recipe {N['b']}", candidates(lines))
        self.assertIn(f"candidate repository {N['b']}", candidates(lines))

    def test_no_delete_happens_while_a_listing_pass_is_paging(self):
        lp = FakeLP()
        for c in "abcde":
            lp.recipe(N[c]); lp.repo(N[c])
        run_main(sweep_argv(delete=True), lp)
        for kind in ("snap", "git"):
            for p in {c[2] for c in lp.calls if c[0] == "page" and c[1] == kind}:
                idx = [i for i, c in enumerate(lp.calls) if c[:3] == ("page", kind, p)]
                between = lp.calls[idx[0]:idx[-1] + 1]
                self.assertFalse(any(c[0] == "delete" for c in between), (kind, p))
        self.assertEqual(sorted(n for k, n in lp.deletes() if k == "snap"), sorted(N[c] for c in "abcde"))

    def test_passes_stop_after_one_that_adds_nothing_and_never_exceed_five(self):
        lp = FakeLP(); lp.recipe(N["a"])
        lpc.collect(lambda: lp.snaps.findByOwner(owner=lp.me), lambda r: True)
        self.assertEqual(lp.passes["snap"], 2)
        lp2 = FakeLP(); names = [N[c] for c in "0123456789"]
        for n in names:
            lp2.recipe(n)
        lp2.hidden_in_pass = {("snap", k): set(names[k:]) for k in range(1, 11)}   # pass k shows k entries
        found = lpc.collect(lambda: lp2.snaps.findByOwner(owner=lp2.me), lambda r: True)
        self.assertEqual((lp2.passes["snap"], len(found)), (5, 5))

    def test_an_object_still_present_after_its_delete_is_deleted_again_at_most_five_rounds(self):
        lp = FakeLP(); lp.recipe(N["a"], sticky=True); lp.repo(N["a"])
        rc, lines = run_main(sweep_argv(delete=True), lp)
        self.assertIn("still present: 1 recipes, 0 repositories", lines)
        self.assertEqual(lp.deletes().count(("snap", N["a"])), 5)
        self.assertEqual(lines[-1], "left after 5 rounds: 1 recipes, 0 repositories")   # plan rev 2

    def test_a_delete_run_that_empties_everything_says_so(self):
        lp = FakeLP(); lp.recipe(N["a"]); lp.repo(N["a"])
        rc, lines = run_main(sweep_argv(delete=True), lp)
        self.assertEqual(lp.deletes(), [("snap", N["a"]), ("git", N["a"])])
        self.assertEqual(lines[-1], "final pass: nothing left to delete")

    def test_min_age_below_one_hour_is_refused(self):
        lp = FakeLP(); lp.recipe(N["a"], created=YOUNG)
        rc, lines = run_main(sweep_argv(delete=True, hours="0"), lp)
        self.assertEqual((rc, lp.deletes()), (2, []))

    def test_me_that_fails_stops_the_sweep_with_one_fixed_line(self):
        for exc, want in ((FakeHTTPError(503, "SECRET-BODY"), "error http 503"), (TimeoutError("SECRET-BODY"), "error TimeoutError")):
            with self.subTest(want=want):
                lp = FakeLP(); lp.recipe(N["a"]); lp.repo(N["a"])
                type(lp).me = property(lambda self, e=exc: (_ for _ in ()).throw(e))
                try:
                    rc, lines = run_main(sweep_argv(delete=True), lp)
                finally:
                    del type(lp).me
                self.assertEqual((rc, lines), (1, [f"::error::sweep stopped: {want}"]))
                self.assertEqual(lp.deletes(), [])

    def test_a_listing_that_fails_stops_the_sweep_with_a_fixed_line_and_deletes_nothing(self):
        lp = FakeLP(); lp.recipe(N["a"]); lp.repo(N["a"])
        def broken(owner):
            raise FakeHTTPError(502, "SECRET-BODY")
        lp.snaps.findByOwner = broken
        rc, lines = run_main(sweep_argv(delete=True), lp)
        self.assertEqual((rc, lines), (1, ["::error::sweep stopped: error http 502"]))
        self.assertEqual(lp.deletes(), [])

    def test_one_object_that_cannot_be_read_warns_and_the_sweep_goes_on(self):
        lp = FakeLP(); lp.recipe(N["a"]); lp.repo(N["a"]); lp.recipe(N["b"]); lp.repo(N["b"])
        bad = lp.recipes[0]
        type(bad).builds = property(lambda self: (_ for _ in ()).throw(FakeHTTPError(500, "SECRET-BODY"))
                                    if self.name == N["a"] else [SimpleNamespace(buildstate="Successfully built")])
        try:
            rc, lines = run_main(sweep_argv(delete=True), lp)
        finally:
            del type(bad).builds
        self.assertEqual(rc, 0)
        self.assertIn(f"::warning::recipe {N['a']}: error http 500", lines)
        self.assertIn(("snap", N["b"]), lp.deletes())
        self.assertNotIn(("snap", N["a"]), lp.deletes())
        self.assertFalse(any("SECRET-BODY" in l for l in lines))

    def test_a_recipe_that_turns_busy_after_listing_is_not_deleted_and_keeps_its_repository(self):
        lp = FakeLP()
        for c in "abc":
            lp.recipe(N[c]); lp.repo(N[c])
        real_load = lp.load
        def load(link):
            o = real_load(link)
            if o.name == N["b"] and o._kind == "snap":      # the change shows only on the re-read
                o.builds = [SimpleNamespace(buildstate="Currently building")]
            return o
        lp.load = load
        rc, lines = run_main(sweep_argv(delete=True), lp)
        self.assertEqual(rc, 0)
        self.assertNotIn(("snap", N["b"]), lp.deletes())
        self.assertNotIn(("git", N["b"]), lp.deletes())
        self.assertIn(f"::warning::skipped recipe {N['b']}: it changed since it was listed", lines)
        self.assertIn(f"::warning::kept repository {N['b']}: its recipe was not deleted", lines)
        for c in "ac":
            self.assertIn(("snap", N[c]), lp.deletes())
            self.assertIn(("git", N[c]), lp.deletes())

    def test_a_repository_that_turns_young_after_listing_is_not_deleted(self):
        lp = FakeLP()
        lp.repo(N["a"]); lp.repo(N["b"])
        real_get = lp.git_repositories.getByPath
        def get(path):
            g = real_get(path)
            if g is not None and g.name == N["a"]:          # the change shows only on the re-read
                g.date_created = YOUNG
            return g
        lp.git_repositories.getByPath = get
        rc, lines = run_main(sweep_argv(delete=True), lp)
        self.assertEqual(lp.deletes(), [("git", N["b"])])
        self.assertIn(f"::warning::skipped repository {N['a']}: it changed since it was listed", lines)

    def test_a_bad_min_age_never_logs_in(self):
        def login(credentials, cache_dir):
            raise AssertionError("login called")
        lines = []
        rc = lpc.main(sweep_argv(hours="0"), login=login, now=NOW, out=lines.append)
        self.assertEqual(rc, 2)

    def test_a_candidate_whose_builds_fail_on_the_second_read_warns_and_the_sweep_goes_on(self):
        lp = FakeLP(); lp.recipe(N["a"]); lp.recipe(N["b"])
        reads = {N["a"]: 0}
        def builds(self):
            if self.name == N["a"]:
                reads[N["a"]] += 1
                if reads[N["a"]] > 1:                        # busy_state read it once
                    raise FakeHTTPError(500, "SECRET-BODY")
            return [SimpleNamespace(buildstate="Successfully built")]
        type(lp.recipes[0]).builds = property(builds)
        try:
            rc, lines = run_main(sweep_argv(), lp)
        finally:
            del type(lp.recipes[0]).builds
        self.assertEqual(rc, 0)
        self.assertIn(f"::warning::recipe {N['a']}: error http 500", lines)
        self.assertIn(f"candidate recipe {N['b']} created 2026-12-06T12:00Z builds Successfully built", lines)


if __name__ == "__main__":
    unittest.main()
