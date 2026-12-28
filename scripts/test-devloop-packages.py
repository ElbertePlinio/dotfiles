"""Temporary Git remotes and fake gh, cargo and fvm check the PR cycle. No network."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "dot_local/bin/executable_devloop-packages"
MANIFESTS = {"pickforge-cli-ui": "packages/cli_ui/Cargo.toml", "pickforge-ui-tokens": "packages/ui_tokens/Cargo.toml",
             "pickforge_brand": "packages/flutter_brand/pubspec.yaml"}
CLONES = {"platform": ("Pickforge/pickforge-platform", "pickforge/pickforge-platform"),
          "lalia": ("Pickforge/pickscribe", "pickforge/lalia"), "talanton": ("Pickforge/pickcheck", "pickforge/talanton")}
FAKE = r'''#!/usr/bin/env python3
import json, os, re, subprocess, sys
from pathlib import Path
home = Path(os.environ["HOME"])
name = Path(sys.argv[0]).name
def version(sha, folder):
    kind = "pubspec.yaml" if folder == "flutter_brand" else "Cargo.toml"
    text = subprocess.check_output(["git", "-C", home / "Projects/Pickforge/pickforge-platform", "show", f"{sha}:packages/{folder}/{kind}"], text=True)
    return re.search(r'^version(?: = "|: )([^"\s]+)', text, re.M)[1]
if name == "cargo":
    lock = '[[package]]\nname = "other"\nversion = "1.0.0"\n'
    for package, sha in re.findall(r'^(pickforge-\S+) = .*rev = "(\w+)"', Path("Cargo.toml").read_text(), re.M):
        lock += f'\n[[package]]\nname = "{package}"\nversion = "{version(sha, package[10:].replace("-", "_"))}"\nsource = "git#{sha}"\n'
    Path("Cargo.lock").write_text(lock)
elif name == "fvm":
    sha = re.search(r"ref: (\w+)", Path("pubspec.yaml").read_text())[1]
    other = "2.0.0" if (home / "drift").exists() else "1.0.0"
    Path("pubspec.lock").write_text(f'packages:\n  other:\n    version: "{other}"\n  pickforge_brand:\n    ref: "{sha}"\n    version: "{version(sha, "flutter_brand")}"\n')
else:
    path, method = sys.argv[2].removeprefix("repos/"), sys.argv[4]
    slug, route = "/".join(path.split("/")[:2]), path.split("/", 2)[2]
    file, fail = home / "gh.json", home / "gh-fail"
    prs = json.loads(file.read_text())
    mode = fail.read_text() if fail.exists() and method != "GET" else ""
    fail.unlink(missing_ok=not mode) if mode else None
    if mode == "before":
        sys.exit("secret remote output")
    if method == "POST":
        data = json.load(sys.stdin)
        assert not any(p["slug"] == slug and p["head"] == data["head"] for p in prs), "duplicate PR"
        out = dict(data, slug=slug, number=len(prs) + 1, state="open", merged_at=None)
        prs.append(out)
    elif route.startswith("pulls?"):
        out = [p for p in prs if p["slug"] == slug and route.endswith("head=pickforge:" + p["head"])]
    else:
        out = next(p for p in prs if p["slug"] == slug and route == f"pulls/{p['number']}")
        if method == "PATCH":
            out.update(json.load(sys.stdin))
    file.write_text(json.dumps(prs))
    if mode == "after":
        sys.exit("secret remote output")
    print(json.dumps(out))
'''


class Packages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.template)
        cls.prepare(cls(), cls.template)

    def runTest(self):
        """Lets setUpClass build the template through an instance."""

    def use(self, home):
        self.home = home
        self.env = {"HOME": str(home), "PATH": f"{home}/bin:{os.environ['PATH']}", "GIT_CONFIG_NOSYSTEM": "1"}
        (home / ".gitconfig").write_text(
            f'[url "{home}/remotes/"]\n\tinsteadOf = git@github.com:\n'
            f'[url "file://{home}/remotes/"]\n\tinsteadOf = ssh://git@github.com/\n'
            "[core]\n\tfsync = none\n[maintenance]\n\tauto = false\n[user]\n\tname = Test\n\temail = test@example.com\n[init]\n\tdefaultBranch = main\n")

    def prepare(self, home):
        self.use(home)
        (home / "bin").mkdir()
        for name in ("gh", "cargo", "fvm"):
            (home / "bin" / name).write_text(FAKE)
            (home / "bin" / name).chmod(0o755)
        (home / "gh.json").write_text("[]")
        release = home / ".config/devloop/release"
        release.mkdir(parents=True)
        shutil.copy(ROOT / "dot_config/devloop/release/prepare.py", release)
        for key, (folder, slug) in CLONES.items():
            self.git(home, "init", "-q", "--bare", home / "remotes" / (slug + ".git"))
            self.git(home, "clone", "-q", f"git@github.com:{slug}.git", home / "Projects" / folder)
            self.git(home, "clone", "-q", f"git@github.com:{slug}.git", home / "author" / key)
        first = self.release("0.1.0", *MANIFESTS)
        rust = '{} = {{ git = "https://github.com/pickforge/pickforge-platform.git", rev = "' + first + '" }}\n'
        brand = f"dependencies:\n  pickforge_brand:\n    git:\n      url: x\n      path: packages/flutter_brand\n      ref: {first}\n"
        self.pin("lalia", {"Cargo.toml": rust.format("pickforge-cli-ui") + rust.format("pickforge-ui-tokens"), "mobile/pubspec.yaml": brand})
        self.pin("talanton", {"Cargo.toml": rust.format("pickforge-cli-ui")})
        for folder, _ in CLONES.values():
            self.git(home / "Projects" / folder, "pull", "-q")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        shutil.copytree(self.template, Path(tmp.name) / "home", symlinks=True)
        self.use(Path(tmp.name) / "home")

    def git(self, cwd, *args):
        return subprocess.run(["git", *map(str, args)], cwd=cwd, env=self.env, check=True, text=True, capture_output=True).stdout.strip()

    def commit(self, key, files, message="change", branch="main"):
        author = self.home / "author" / key
        for name, text in files.items():
            (author / name).parent.mkdir(parents=True, exist_ok=True)
            (author / name).write_text(text)
        self.git(author, "add", "-A")
        self.git(author, "commit", "-qm", message)
        self.git(author, "push", "-q", "origin", "HEAD:" + branch)
        return self.git(author, "rev-parse", "HEAD")

    def release(self, version, *packages, message="feat: new version"):
        return self.commit("platform", {MANIFESTS[p]: f"version: {version}\n" if "_" in p else f'version = "{version}"\n'
                                        for p in packages}, message)

    def pin(self, key, files):
        author = self.home / "author" / key
        for name, text in files.items():
            file = author / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)
            tool = "cargo" if name == "Cargo.toml" else "fvm"
            # The fakes read released versions from the developer's platform clone.
            self.git(self.home / "Projects" / CLONES["platform"][0], "fetch", "-q")
            subprocess.run([self.home / "bin" / tool], cwd=file.parent, env=self.env, check=True)
        self.commit(key, {})

    def tool(self, *args, code=0):
        result = subprocess.run([sys.executable, "-B", TOOL, *args], env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertNotIn("secret", result.stdout + result.stderr)
        return result.stdout

    def sync(self, app="lalia", code=0):
        return self.tool("sync", app, code=code)

    @property
    def prs(self):
        return json.loads((self.home / "gh.json").read_text())

    def close(self, number, merge=False):
        prs = self.prs
        pr = prs[number - 1]
        if merge:
            author = self.home / "author/lalia"
            self.git(author, "fetch", "-q")
            self.git(author, "merge", "-q", "--no-ff", "-m", "merge", "origin/" + pr["head"])
            self.git(author, "push", "-q", "origin", "HEAD:main")
        pr.update(state="closed", merged_at="now" if merge else None)
        (self.home / "gh.json").write_text(json.dumps(prs))

    def remote(self, *args, slug="pickforge/lalia"):
        return self.git(self.home / "remotes" / (slug + ".git"), *args)

    def head(self, number=1):
        return self.remote("rev-parse", self.prs[number - 1]["head"])

    def snapshot(self):
        digest = {}
        for folder, _ in CLONES.values():
            repo = self.home / "Projects" / folder
            for path in sorted(repo.rglob("*")):
                name = path.relative_to(repo)
                if path.is_file() and name.parts[:2] not in ((".git", "objects"), (".git", "worktrees")):
                    digest[f"{folder}/{name}"] = hashlib.sha256(path.read_bytes()).hexdigest()
        return digest

    def test_no_update_even_when_files_changed(self):
        self.commit("platform", {"packages/cli_ui/README.md": "docs"})
        self.assertEqual(self.sync(), "lalia no update\n")
        self.assertEqual((self.prs, self.tool("status", "lalia")), ([], "lalia no update\n"))

    def test_update_opens_one_pr_and_leaves_checkouts_alone(self):
        dev = self.home / "Projects" / CLONES["lalia"][0]
        (dev / "Cargo.toml").write_text("stashed")
        self.git(dev, "stash")
        (dev / "Cargo.toml").write_text("staged")
        self.git(dev, "add", "-A")
        (dev / "Cargo.toml").write_text("unsaved")
        before = self.snapshot()
        self.release("0.2.0", "pickforge-cli-ui", message="feat: closes #7 for pickdeck_theme")
        both = self.release("0.2.0", "pickforge-ui-tokens", message="feat: tokens, closes #8")
        self.assertIn("+pickforge-ui-tokens", self.tool("preview", "lalia"))
        self.assertEqual(self.prs, [])
        self.assertIn("lalia/pull/1", self.sync())
        head = self.head()
        self.assertIn("lalia/pull/1", self.sync())
        self.assertEqual((len(self.prs), self.head()), (1, head))
        self.assertEqual(before.items() ^ self.snapshot().items(), set())
        self.assertFalse((self.home / ".local/state/devloop/packages/checkouts/pickscribe").exists())
        self.assertEqual(self.remote("diff", "--name-only", "main", head).split(), ["Cargo.lock", "Cargo.toml"])
        self.assertEqual(self.remote("show", head + ":Cargo.toml").count(both), 2)
        body = self.prs[0]["body"]
        self.assertTrue(body.startswith("Managed by devloop-packages."))
        self.assertIn("| pickforge-ui-tokens | 0.1.0 | 0.2.0 |", body)
        self.assertIn("`feat: tokens, closes #8`", body)
        self.assertIn("scripts/install.*", body)
        self.assertNotIn("pickdeck", body)

    def test_newer_version_or_conflict_refreshes_the_same_pr(self):
        self.release("0.9.0", "pickforge_brand")
        self.sync()
        first = self.head()
        self.commit("lalia", {"README.md": "unrelated"})
        self.sync()
        self.assertEqual(self.head(), first)
        self.release("0.10.0", "pickforge_brand")
        self.sync()
        second = self.head()
        self.remote("merge-base", "--is-ancestor", first, second)
        self.assertIn("| 0.10.0 |", self.prs[0]["body"])
        pubspec = self.home / "author/lalia/mobile/pubspec.yaml"
        self.commit("lalia", {"mobile/pubspec.yaml": pubspec.read_text().replace("path: packages", "path: ./packages")})
        self.sync()
        self.assertNotEqual(self.head(), second)
        self.remote("merge-tree", "--write-tree", "main", self.head())
        self.assertEqual(len(self.prs), 1)

    def test_app_with_the_design_check_moves_every_pin_to_one_commit(self):
        brand = lambda version, note="": self.commit("platform", {"packages/brand/package.json": f'{{\n  "name": "@pickforge/brand",\n  "version": "{version}"\n}}\n', "packages/brand/note": note})
        first = brand("0.1.0")
        author = self.home / "author/lalia"
        old = self.git(self.home / "author/platform", "rev-parse", first + "~1")
        move = lambda name: (author / name).read_text().replace(old, first)
        tokens = next(line for line in move("Cargo.toml").splitlines() if "ui-tokens" in line) + "\n"
        script = "echo tokens > page.css\necho wrote page.css\n"
        self.pin("lalia", {"Cargo.toml": move("Cargo.toml"), "mobile/pubspec.yaml": move("mobile/pubspec.yaml")})
        self.commit("lalia", {"crates/cursor/Cargo.toml": tokens, "page.css": "", "scripts/design-check.sh": script,
                              "design-system.json": f'{{\n  "platform": "{first}",\n  "paths": ["src/**"]\n}}\n'})
        self.assertEqual(self.sync(), "lalia no update\n")
        # Only the checker has a new version, and the unchanged packages still follow it.
        new = brand("0.2.0", "checker")
        self.assertIn("lalia/pull/1", self.sync())
        head = self.head()
        self.assertEqual(self.remote("diff", "--name-only", "main", head).split(), [
            "Cargo.lock", "Cargo.toml", "crates/cursor/Cargo.toml", "design-system.json", "mobile/pubspec.lock", "mobile/pubspec.yaml", "page.css"])
        for name, count in {"Cargo.toml": 2, "crates/cursor/Cargo.toml": 1, "design-system.json": 1, "mobile/pubspec.yaml": 1}.items():
            text = self.remote("show", f"{head}:{name}")
            self.assertEqual((name, text.count(new), text.count(first)), (name, count, 0))
        self.close(1)
        self.assertEqual(self.sync(), "lalia no update\n")
        self.release("0.2.0", "pickforge-cli-ui")
        self.assertIn("lalia/pull/2", self.sync())
        self.assertIn("You declined @pickforge/brand 0.2.0 before", self.prs[1]["body"])
        self.commit("lalia", {"crates/cursor/Cargo.toml": tokens.replace(first, old)})
        self.assertIn("different pins", self.sync(code=1))

    def test_foreign_push_stops(self):
        self.release("0.2.0", "pickforge_brand")
        self.sync()
        author = self.home / "author/lalia"
        self.git(author, "fetch", "-q")
        self.git(author, "switch", "-q", "--detach", "origin/" + self.prs[0]["head"])
        foreign = self.commit("lalia", {"note": "mine"}, branch=self.prs[0]["head"])
        self.release("0.3.0", "pickforge_brand")
        self.assertIn("someone else", self.sync(code=1))
        self.assertIn("someone else", self.tool("status", "lalia"))
        self.assertEqual((self.head(), len(self.prs)), (foreign, 1))

    def test_closed_versions_stay_closed_until_a_later_one(self):
        self.release("0.2.0", "pickforge_brand", "pickforge-cli-ui")
        self.sync()
        self.close(1)
        for _ in range(2):
            self.assertEqual(self.sync(), "lalia no update\n")
        self.release("0.3.0", "pickforge_brand")
        self.assertIn("lalia/pull/2", self.sync())
        self.assertNotIn("pickforge-cli-ui", self.prs[1]["body"])
        self.assertNotEqual(self.prs[0]["head"], self.prs[1]["head"])

    def test_reopened_pr_takes_the_next_version(self):
        self.release("0.2.0", "pickforge_brand")
        self.sync()
        self.close(1)
        self.sync()
        prs = self.prs
        prs[0]["state"] = "open"
        (self.home / "gh.json").write_text(json.dumps(prs))
        self.release("0.3.0", "pickforge_brand")
        self.assertIn("lalia/pull/1", self.sync())
        self.assertEqual(len(self.prs), 1)
        self.assertIn("| 0.3.0 |", self.prs[0]["body"])
        self.release("0.4.0", "pickforge_brand")
        (self.home / "gh-fail").write_text("before")
        self.assertIn("gh api failed", self.sync(code=1))
        self.close(1)
        self.sync()
        prs = self.prs
        prs[0]["state"] = "open"
        (self.home / "gh.json").write_text(json.dumps(prs))
        self.assertIn("lalia/pull/1", self.sync())
        self.assertIn("| 0.4.0 |", self.prs[0]["body"])

    def test_package_adopted_elsewhere_leaves_the_pr(self):
        self.release("0.2.0", "pickforge_brand")
        new = self.release("0.2.0", "pickforge-cli-ui")
        self.sync()
        old = self.home / "author/lalia/Cargo.toml"
        lines = [line.rsplit('rev = "', 1)[0] + f'rev = "{new}" }}' if "cli-ui" in line else line for line in old.read_text().splitlines()]
        self.pin("lalia", {"Cargo.toml": "\n".join(lines) + "\n"})
        self.assertIn("lalia/pull/1", self.sync())
        self.assertNotIn("pickforge-cli-ui", self.prs[0]["body"])
        self.assertEqual(self.remote("diff", "--name-only", "main", self.head()).split(), ["mobile/pubspec.lock", "mobile/pubspec.yaml"])

    def test_merge_starts_fresh(self):
        self.release("0.2.0", "pickforge_brand")
        self.sync()
        self.close(1, merge=True)
        self.assertEqual(self.sync(), "lalia no update\n")
        self.release("0.3.0", "pickforge_brand")
        self.assertIn("lalia/pull/2", self.sync())
        self.assertIn("| 0.2.0 | 0.3.0 |", self.prs[1]["body"])

    def test_interrupted_runs_recover_without_duplicates(self):
        hook = self.home / "Projects" / CLONES["lalia"][0] / ".git/hooks/pre-push"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        self.release("0.2.0", "pickforge_brand")
        self.assertIn("git push failed", self.sync(code=1))
        self.assertEqual(self.remote("branch", "--format=%(refname:short)"), "main")
        hook.unlink()
        for number, mode in enumerate(("before", "after"), 1):
            self.release(f"0.{number + 2}.0", "pickforge_brand")
            (self.home / "gh-fail").write_text(mode)
            self.assertIn("gh api failed", self.sync(code=1))
            self.assertIn(f"lalia/pull/{number}", self.sync())
            self.assertEqual(len(self.prs), number)
            self.close(number, merge=True)
        self.release("0.5.0", "pickforge_brand")
        self.sync()
        self.release("0.6.0", "pickforge_brand")
        (self.home / "gh-fail").write_text("before")
        self.assertIn("gh api failed", self.sync(code=1))
        self.sync()
        self.assertEqual(len(self.prs), 3)
        self.assertIn("| 0.6.0 |", self.prs[2]["body"])

    def test_unrelated_lockfile_change_stops_only_that_app(self):
        self.release("0.2.0", "pickforge_brand", "pickforge-cli-ui")
        (self.home / "drift").touch()
        out = self.tool("sync", code=1)
        self.assertIn("lalia blocked: mobile/pubspec.lock changed other entries", out)
        self.assertIn("talanton https://github.com/pickforge/talanton/pull/1", out)
        self.assertEqual([p["slug"] for p in self.prs], ["pickforge/talanton"])
        status = self.home / ".local/state/devloop/packages/lalia.status"
        status.unlink()
        status.mkdir()
        self.assertIn("talanton https://github.com/pickforge/talanton/pull/1", self.tool("sync", code=1))
        self.assertEqual(self.remote("branch", "--format=%(refname:short)"), "main")


def main():
    """Each case waits on many short Git processes, so run four at a time on one template."""
    Packages.setUpClass()
    cases = [Packages(name) for name in unittest.defaultTestLoader.getTestCaseNames(Packages)]
    results = [unittest.TestResult() for _ in cases]
    try:
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda case, result: case.run(result), cases, results))
    finally:
        Packages.doClassCleanups()
    for case, result in zip(cases, results):
        print("ok  " if result.wasSuccessful() else "FAIL", case.id())
        for _, trace in result.failures + result.errors:
            print(trace)
    return not all(result.wasSuccessful() for result in results)


if __name__ == "__main__":
    sys.exit(main())
