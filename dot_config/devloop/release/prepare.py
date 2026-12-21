"""Prepare release metadata at an exact nightly revision without editing a checkout."""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Git tree of reviewed workflows after the one-time draft-only changes.
WORKFLOWS = {
    "panteao": "ece185eac474a48a3713b21c545e29f5e4bacc46",
    "candil": "00444c13e74de63258eb1cb7589c81d2e0e4caf1",
    "mudinha": "75476a34b49d73a4e0d38fb1eb3a90e93fd87cac",
    "capture360": "75476a34b49d73a4e0d38fb1eb3a90e93fd87cac",
    "picklog": "75d8a2f31e10a7281af429131804e8e1f8b24368",
    "construapp": "d144caca95431ef2de359633a684c23092a8bd93",
    "pi-kit": "b1a09a8ba72b0b0cffcce2cc4bf4259c80b14e74",
    "pickpilot": "127b65cfc5af8edff612dd3d316753425a64ab8a",
    "ata": "20c6e505c7f11bd53cd65f6d849a561e59cd4780",
    "pickforge": "c780fa5a3d450925bc9125365cf4630dd7074cd6",
    "pickscribe": "f0683aa2a1c7db722bdb189b33fca775de6f2ec0",
    "pickcheck": "25f354b7e5b95ff7d926a8e24cc50a8052a12d16",
}
ORIGINAL = {
    "pickscribe": "c15a9b9672b293e434712692903252a063c3a4ba",
    "pickforge": "37a5441efabb31cb2c62590692c3770704f322e3",
    "pickcheck": "6ef189ba4b8c2940ac7c5031c172991e724d431c",
}
# One PR per product. The desktop and phone variants share their release version.
APPS = {
    "pickforge": ("Brontes", "pickforge/brontes", "Cargo.toml"),
    "pickscribe": ("Lalia", "pickforge/lalia", "Cargo.toml"),
    "pickcheck": ("Talanton", "pickforge/talanton", "Cargo.toml"),
    "panteao": ("Panteão", "ElbertePlinio/pickdeck", "app/pubspec.yaml"),
    "candil": ("Candil", "ElbertePlinio/candil", "app/pubspec.yaml"),
    "mudinha": ("Mudinha", "ElbertePlinio/mudinha", "app/pubspec.yaml"),
    "capture360": ("Capture360", "ElbertePlinio/mudinha", "spikes/capture360/pubspec.yaml"),
    "picklog": ("Picklog", "ElbertePlinio/my-games-list", "pubspec.yaml"),
    "construapp": ("ConstruApp", "ElbertePlinio/construapp", "pubspec.yaml"),
    "pi-kit": ("pi-kit", "ElbertePlinio/pi-kit", "package.json"),
    "pickpilot": ("Pickpilot", "ElbertePlinio/pickpilot", "package.json"),
    "ata": ("Ata", "ElbertePlinio/ata", "package.json"),
}
NOTES = "docs/releases/UNRELEASED.md"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def run(*args, cwd=None, data=None, env=None):
    r = subprocess.run(args, cwd=cwd, input=data, env=env, text=True,
                       capture_output=True, timeout=120)
    if r.returncode:
        # Never copy credentials, private bodies, or remote URLs to the journal.
        raise ValueError(f"{args[0]} {args[1]} failed ({r.returncode})")
    return r.stdout


def updated(text, pattern, value, count=1):
    result, n = re.subn(pattern, lambda m: m[1] + value, text, flags=re.M)
    require(n == count, "version or lockfile mismatch")
    return result


def next_version(old, lalia=False):
    semver, _, build = old.partition("+")
    require(re.fullmatch(r"\d+\.\d+\.\d+", semver), "unsupported version")
    major, minor, patch = map(int, semver.split("."))
    version = f"{major}.{minor}.{patch+1}"
    if not build:
        return version
    code = int(build) + 1
    if lalia:
        require(code == major*10000 + minor*100 + patch+1 and patch < 99,
                "check Lalia versionCode")
    require(0 < code <= 2100000000, "invalid Android counter")
    return f"{version}+{code}"


class Candidate:
    def __init__(self, key, repo, sha):
        self.key, self.repo, self.sha = key, repo, sha
        self.name, self.slug, self.file = APPS[key]
        self.files = {}
        self.old = self.version()
        self.new = next_version(self.old)
        self.scope = str(Path(self.file).parent)
        self.notes = NOTES if self.scope == "." else f"{self.scope}/{NOTES}"

    def git(self, *args, **kwargs):
        return run("git", *args, cwd=self.repo, **kwargs).strip()

    def read(self, path):
        return run("git", "show", self.sha + ":" + path, cwd=self.repo)

    def version(self):
        text = self.read(self.file)
        if self.file == "package.json":
            return json.loads(text).get("version", "0.0.0")
        pattern = r'^version = "([^"]+)"$' if self.file == "Cargo.toml" else r"^version: (\S+)$"
        match = re.search(pattern, text, re.M)
        require(match, "missing version")
        return match[1]

    def baseline(self):
        return self.git("log", "-1", "--first-parent", "--format=%H",
                        "-G", r'^version[: ]|^  "version":', self.sha, "--", self.file)

    def changes(self):
        base = self.baseline()
        span = f"{base}..{self.sha}" if base else self.sha
        lines = self.git("log", "--first-parent", "--format=%h %s", span,
                         "--", self.scope).splitlines()
        return [line for line in lines if not re.match(r"^\w+ chore\(release\):", line)]

    def set_json(self, path):
        text = self.read(path)
        if self.key == "ata" and "version" not in json.loads(text):
            text = text.replace("{", '{\n  "version": "' + self.new + '",', 1)
        else:
            text = updated(text, r'^(  "version": ")' + re.escape(self.old) + '"', self.new + '"')
        require(json.loads(text)["version"] == self.new, "package version")
        self.files[path] = text

    def flutter(self, path, lalia=False):
        text = self.read(path)
        match = re.search(r'^version: (\S+)$', text, re.M)
        require(match, "missing Flutter version")
        before = match[1]
        require(before.split("+")[0] == self.old.split("+")[0] and "+" in before,
                "Flutter version mismatch")
        version = next_version(before, lalia)
        self.files[path] = updated(text, r'^(version: )\S+$', version)

    def cargo(self):
        old = re.escape(self.old)
        self.files[self.file] = updated(self.read(self.file), r'^(version = ")' + old + '"$', self.new + '"')
        pattern = r'(^name = "pickforge-[^"]+"\nversion = ")' + old + '"$'
        self.files["Cargo.lock"] = updated(self.read("Cargo.lock"), pattern, self.new + '"',
                                         1 if self.key == "pickscribe" else 2)
        if self.key == "pickscribe":
            self.flutter("mobile/pubspec.yaml", True)
        elif self.key == "pickcheck":
            self.files["fuzz/Cargo.lock"] = updated(self.read("fuzz/Cargo.lock"), pattern, self.new + '"')
            pin = "crates/cli/Cargo.toml"
            self.files[pin] = updated(self.read(pin), r'^(pickforge-talanton-core = .*version = "=)' + old + '"', self.new + '"')
            self.files["action.yml"] = updated(self.read("action.yml"), r"^(    default: ')" + old + "'$", self.new + "'")
        else:
            paths = self.git("ls-tree", "-r", "--name-only", self.sha, "packages").splitlines()
            packages = [p for p in paths if re.fullmatch("packages/[^/]+/package.json", p)]
            for path in ["package.json", *packages]:
                self.set_json(path)
            self.files["bun.lock"] = updated(self.read("bun.lock"), r'^(      "version": ")' + old + '"', self.new + '"', len(packages))

    def panteao_notes(self, changes):
        path = "app/assets/release_notes.json"
        entries = json.loads(self.read(path))
        require(entries[0]["version"] == self.old.split("+")[0], "Panteão notes out of sync")
        version = self.new.split("+")[0]
        if self.git("ls-tree", self.sha, "--", "tools/release_notes.py"):
            # The repo generator at this exact revision writes the human highlights.
            with tempfile.TemporaryDirectory() as tmp:
                script = Path(tmp) / "release_notes.py"
                script.write_text(self.read("tools/release_notes.py"))
                r = subprocess.run([sys.executable, "-I", str(script), "stable", "--repo", self.repo,
                                    "--head", self.sha, "--version", version],
                                   env=dict(os.environ, RELEASE_NOTES_WRITER="claude"),
                                   text=True, capture_output=True, timeout=1800)  # The generator bounds its writer at 600 s.
            require(r.returncode == 0, "Panteão release notes generator failed")
            entry = json.loads(r.stdout)
            require(entry["version"] == version, "Panteão notes version")
            self.files[path] = json.dumps([entry, *entries], ensure_ascii=False, indent=2) + "\n"
            return
        date = self.git("show", "-s", "--format=%cd", "--date=format-local:%d/%m/%Y", self.sha)
        entry = {"version": version, "date": date}
        if any("send composer videos" in line for line in changes):
            entry["Correções"] = ["Os vídeos anexados na conversa chegam ao Hermes como arquivos da sessão."]
        areas = {"chat": "nas conversas", "bots": "nos bots", "desktop": "no computador",
                 "settings": "nas configurações", "conversations": "na lista de conversas"}
        topics = [desc for key, desc in areas.items() if any(
            "(" + key + ")" in c and "send composer videos" not in c for c in changes)]
        if topics or "Correções" not in entry:
            entry["Melhorias"] = ["Atualizações " + (", ".join(topics) or "no aplicativo") + "."]
        self.files[path] = json.dumps([entry, *entries], ensure_ascii=False, indent=2) + "\n"

    def write_notes(self, changes):
        # Preserve authored notes, excluding the previous release and template instructions.
        previous = ""
        if self.git("ls-tree", self.sha, "--", self.notes):
            previous = self.read(self.notes)
            if previous.startswith("# Unreleased"):
                previous = previous.split("\n# ", 1)[0].split("\n", 1)[-1]
            elif previous.startswith("# Pickforge <version>"):
                previous = previous.split("## Validation")[0].split("## Changes")[-1]
            elif self.key == "pickscribe" and self.git("rev-parse", self.sha + ":" + self.notes) == "a1558491fa284623f0a604be150f5976b6d1d861":
                # The edited 0.4.0 history mixes older release copy and new artwork.
                archive = "docs/releases/0.4.0.md"
                require(not self.git("ls-tree", self.sha, "--", archive), "release history already exists")
                self.files[archive] = previous
                previous = ("Desktop updates preserve dictation data. The Calliope portrait now uses "
                            "an orange waveform on desktop and in the Android launcher and bubble.")
            elif previous.startswith("# " + self.name + " ") or previous.startswith("# Pickforge Lalia "):
                base = self.baseline()
                require(base, "review release notes without baseline")
                if self.git("diff", "--name-only", base, self.sha, "--", self.notes):
                    prior = run("git", "show", base + ":" + self.notes, cwd=self.repo)
                    require(previous.startswith(prior), "review edited release notes")
                    previous = previous[len(prior):]
                else:
                    previous = ""
            else:
                raise ValueError("review existing release notes")
        lines = [f"# {self.name} {self.new}", "", previous.strip(), "", "## Included changes", ""]
        for change in changes:
            short, _, subject = change.partition(" ")
            if subject.startswith("Merge pull request "):
                subject = self.git("show", "-s", "--format=%b", short).split("\n")[0] or subject
            # Quote subjects as plain text. They cannot close issues or mention users.
            subject = subject.replace("`", "'").replace("@", "＠").replace("<", "‹").replace(">", "›")
            lines.append(f"- `{short}` `{subject[:160]}`")
        self.files[self.notes] = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)) + "\n"

    def tree(self, index, changes):
        if self.file == "Cargo.toml":
            self.cargo()
        elif self.file == "package.json":
            self.set_json(self.file)
        else:
            self.flutter(self.file)
        if self.key == "panteao":
            self.panteao_notes(changes)
        self.write_notes(changes)
        env = dict(os.environ, GIT_INDEX_FILE=str(index))
        self.git("read-tree", self.sha, env=env)
        for path, text in self.files.items():
            entry = self.git("ls-tree", self.sha, "--", path)
            require(not entry or entry.startswith("100644 blob "), "unexpected file type")
            blob = self.git("hash-object", "-w", "--stdin", data=text)
            self.git("update-index", "--add", "--cacheinfo", "100644", blob, path, env=env)
        if self.key in ORIGINAL and self.git("rev-parse", self.sha + ":.github/workflows") == ORIGINAL[self.key]:
            self.git("apply", "--cached", str(HERE / (self.key + ".patch")), env=env)
        return self.git("write-tree", env=env)
