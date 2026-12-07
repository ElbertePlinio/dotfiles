#!/usr/bin/env python3
import sys
sys.dont_write_bytecode = True
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "dot_agents/skills/report-page"
SOURCE = SKILL / "scripts/render.py"
spec = importlib.util.spec_from_file_location("report_page", SOURCE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
       b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82")


class Tags(HTMLParser):
    """Collect what a browser would see: tag names, attribute names and link targets."""

    def __init__(self):
        super().__init__()
        self.tags, self.attrs, self.links, self.copies = set(), set(), [], []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        self.attrs.update(name for name, _ in attrs)
        self.links.extend(value or "" for name, value in attrs if name in ("href", "src"))
        self.copies.extend(value or "" for name, value in attrs if name == "data-text")


def page(report, base=Path(".")):
    module.validate(report)
    return module.render(report, base)


def seen_in(body):
    seen = Tags()
    seen.feed(body)
    return seen


def card_page(item, **top):
    return page(dict({"title": "t", "sections": [{"title": "s", "items": [dict({"title": "c"}, **item)]}]}, **top))


class ReportPageTest(unittest.TestCase):
    def test_schema_example_is_valid(self):
        example = re.search(r"```json\n(.*?)\n```", (SKILL / "references/schema.md").read_text(), re.S).group(1)
        module.validate(json.loads(example))

    def test_first_format_still_renders(self):
        # The report format the first project skills wrote; their saved reports must keep working.
        report = {
            "title": "PR #1 review", "subtitle": "`code`", "pr_url": "https://github.com/o/r/pull/1",
            "verdict": {"label": "Approve", "tone": "success"},
            "stats": [{"label": "CI", "value": "All pass", "tone": "success"}],
            "sections": [
                {"title": "Findings", "empty": "None.", "count": True, "items": [{
                    "n": 1, "title": "T", "tag": "Worth it", "tone": "warning", "where": "lib/a.dart:230",
                    "link": "https://example.com/x", "meta": ["AC 7"], "fields": [{"label": "Why", "text": "x"}],
                    "copy": [{"label": "Comment", "text": "raw"}]}]},
                {"title": "Matrix", "table": {"columns": ["#"], "rows": [["1", {"text": "ok", "tone": "success"}]]}},
                {"title": "Notes", "list": [{"label": "CI", "text": "All pass."}, "A plain line."]},
            ],
        }
        self.assertIn("Worth it", page(report))

    def test_report_text_cannot_inject_markup(self):
        attack = '<img src=x onerror=alert(1)>"\'</script><script>alert(2)</script>'
        report = {
            "title": attack, "subtitle": attack, "summary": attack,
            "verdict": {"label": attack, "tone": "info"},
            "needs": [{"title": attack, "text": attack, "options": [attack, {"label": attack, "reply": attack}]}],
            "stats": [{"label": attack, "value": attack, "note": attack}],
            "facts": [{"label": attack, "value": attack, "copy": True, "link": "javascript:alert(1)"}],
            "sections": [{"title": attack, "note": attack, "text": "```\n" + attack + "\n```\n- " + attack, "items": [{
                "n": attack, "title": attack, "tag": attack, "where": attack, "link": "javascript:alert(1)",
                "meta": [attack], "text": attack, "fields": [{"label": attack, "text": attack}],
                "code": [{"label": attack, "lang": "diff", "text": "+" + attack}],
                "copy": [{"label": attack, "text": attack}]}],
                "steps": [{"label": attack, "note": attack}], "list": [attack, {"label": attack, "text": attack}],
                "table": {"columns": [attack], "rows": [[attack, {"text": attack, "tone": "info"}]]}}],
        }
        seen = seen_in(page(report).split("<body>", 1)[1].rsplit("<script>", 1)[0])
        self.assertFalse(seen.tags & {"img", "script", "iframe", "style"}, seen.tags)
        self.assertFalse([name for name in seen.attrs if name.startswith("on")])
        self.assertFalse([link for link in seen.links if not link.startswith("https://")], seen.links)

    def test_copy_text_is_kept_exactly(self):
        # A browser drops a newline right after <pre> and reads a bare carriage return as a newline.
        raw = "\nUse `flush()` and **keep** <this> & \"that\".\r\n  Second line.\rThird."
        body = card_page({"copy": [{"label": "Comment", "text": raw}], "code": [{"text": raw}]})
        self.assertFalse([text for text in re.findall(r'data-text="([^"]*)"', body) if "\r" in text])
        self.assertEqual(seen_in(body).copies, [raw, raw])
        self.assertIn('<pre class="raw">\n\nUse', body)
        need = {"title": "n", "options": [{"label": "Yes", "reply": raw}], "copy": [{"text": raw}]}
        facts = [{"label": "Branch", "value": raw, "copy": True},
                 {"label": "PR", "value": raw, "copy": True, "link": "https://example.com/pr"}]
        self.assertEqual(seen_in(page({"title": "t", "needs": [need], "facts": facts})).copies, [raw] * 4)

    def test_a_fact_link_holds_no_second_link(self):
        fact = {"label": "Run", "value": "https://example.com/shown", "link": "https://example.com/target"}
        body = page({"title": "t", "facts": [fact]})
        self.assertIn('<a href="https://example.com/target">https://example.com/shown</a>', body)
        self.assertEqual(seen_in(body.split("<body>", 1)[1]).links, ["https://example.com/target"])

    def test_where_links_to_the_pull_request_line_or_the_file(self):
        item = {"title": "c", "where": "lib/a.dart:230"}
        section = {"title": "s", "items": [item]}
        digest = hashlib.sha256(b"lib/a.dart").hexdigest()
        self.assertIn(f'href="https://github.com/o/r/pull/1/files#diff-{digest}R230"',
                      page({"title": "t", "pr_url": "https://github.com/o/r/pull/1/", "sections": [section]}))
        self.assertIn('href="https://github.com/o/r/blob/abc/lib/a.dart#L230"',
                      page({"title": "t", "source_url": "https://github.com/o/r/blob/abc", "sections": [section]}))
        odd = card_page({"where": "my docs/a#b.md:7 (intro)"}, source_url="https://github.com/o/r/blob/abc")
        self.assertIn('href="https://github.com/o/r/blob/abc/my%20docs/a%23b.md#L7"', odd)

    def test_a_card_link_shows_without_a_place(self):
        body = card_page({"link": "https://example.com/run/7"})
        self.assertIn('<a href="https://example.com/run/7"><code>example.com/run/7</code></a>', body)
        self.assertIn("**Link:** https://example.com/run/7", module.text_report(
            {"title": "t", "sections": [{"title": "s", "items": [{"title": "c", "link": "https://example.com/run/7"}]}]}))

    def test_bold_marks_stay_out_of_a_bare_link(self):
        body = card_page({"text": "See **https://example.com/a** and *https://example.com/b*."})
        self.assertIn('<b><a href="https://example.com/a">https://example.com/a</a></b>', body)
        self.assertIn('<i><a href="https://example.com/b">https://example.com/b</a></i>', body)

    def test_bad_reports_name_every_problem(self):
        # One report holds shape problems and value problems, and the error names all of them.
        report = {"title": "t", "verdit": {}, "sections": [{"items": [{"title": "c", "tone": "danger", "copy": "text"}]}],
                  "stats": [{"label": "x"}, {"label": "y", "progress": [3, 2]}, {"label": "z", "progress": ["1", 2]}, 5],
                  "needs": [{"title": "n", "options": ["a"], "recommended": 4}, {"title": "m", "recommended": "0"},
                            {"title": "o", "options": {}, "recommended": 0, "text": "a\0b"},
                            {"title": "p", "options": ["a\0b", "\ud83d"], "copy": [{"text": "\ud83d"}]}]}
        with self.assertRaises(module.ReportError) as raised:
            module.validate(report)
        for part in ("unknown key 'verdit'", "report.sections[0]: missing 'title'", "unknown tone 'danger'",
                     "report.sections[0].items[0].copy: must be a list",
                     "report.stats[0]: needs 'value' or 'progress'", "report.stats[1].progress: must be [done, total]",
                     "report.stats[2].progress[0]: must be a whole number", "report.stats[3]: must be an object",
                     "report.needs[0].recommended: must be the position", "report.needs[1].recommended: must be a whole",
                     "report.needs[2].options: must be a list", "report.needs[2].text: holds a NUL character",
                     "report.needs[3].options[0]: holds a NUL character", "report.needs[3].options[1]: holds half",
                     "report.needs[3].copy[0].text: holds half of a character pair"):
            self.assertIn(part, str(raised.exception))
        self.assertNotIn("report.needs[2].recommended", str(raised.exception))
        for wrong in ([], "text", {"title": "t", "stats": {}, "needs": 3}):
            with self.assertRaises(module.ReportError):
                module.validate(wrong)

    def test_local_images_go_inside_the_page_and_other_files_do_not(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            (base / "shot.png").write_bytes(PNG)
            (base / "secret.txt").write_text("token")
            section = {"title": "s", "images": [{"src": "shot.png", "caption": "After"}]}
            self.assertIn('src="data:image/png;base64,', page({"title": "t", "sections": [section]}, base))
            section["images"][0]["src"] = "secret.txt"
            with self.assertRaisesRegex(module.ReportError, "not a PNG"):
                page({"title": "t", "sections": [section]}, base)
            # A page that loads an image from the network loses it offline.
            for src in ("https://example.com/shot.png", "data:image/png;base64,AAAA"):
                section["images"][0]["src"] = src
                with self.assertRaisesRegex(module.ReportError, "must be a local file"):
                    page({"title": "t", "sections": [section]}, base)

    def test_text_form_holds_the_decisions_and_the_drafts(self):
        report = {"title": "PR #1", "verdict": {"label": "Approve"}, "pr_url": "https://github.com/o/r/pull/1",
                  "needs": [{"title": "Post?", "options": ["Yes", {"label": "No", "reply": "Do not post."}],
                             "recommended": 0}],
                  "sections": [{"title": "Findings", "items": [{"n": 1, "title": "T", "tag": "Blocker",
                                "where": "a.dart:2", "copy": [{"label": "Comment", "text": "line one\nline two"}]}]}]}
        module.validate(report)
        text = module.text_report(report)
        for part in ("PR #1 · Approve", "PR: https://github.com/o/r/pull/1", "Options: Yes (recommended) | No",
                     "Reply for No: Do not post.", "## 1 · T · Blocker", "**Where:** a.dart:2", "> line one\n> line two"):
            self.assertIn(part, text)

    def test_command_writes_the_page_and_reports_bad_json(self):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "report.json"
            report.write_text(json.dumps({"title": "t"}))
            done = subprocess.run([sys.executable, "-I", str(SOURCE), str(report)], capture_output=True, text=True)
            self.assertEqual(done.stdout.strip(), str(report.with_suffix(".html").resolve()))
            self.assertIn("<title>t</title>", report.with_suffix(".html").read_text())
            report.write_text("{")
            failed = subprocess.run([sys.executable, "-I", str(SOURCE), str(report)], capture_output=True, text=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("render.py: cannot read", failed.stderr)

    def run_in(self, folder, name, report, *flags):
        path = Path(folder) / name
        path.write_text(json.dumps(report))
        return path, subprocess.run([sys.executable, "-I", str(SOURCE), *flags, str(path)], capture_output=True, text=True)

    def test_command_never_writes_over_the_report_or_its_images(self):
        with tempfile.TemporaryDirectory() as folder:
            # A report whose own name is the page name.
            path, failed = self.run_in(folder, "report.html", {"title": "t"})
            self.assertIn("this name is taken", failed.stderr)
            self.assertEqual(json.loads(path.read_text()), {"title": "t"})
            # A page name that is a hard link to the report.
            (Path(folder) / "linked.json").write_text("{}")
            os.link(Path(folder) / "linked.json", Path(folder) / "linked.html")
            path, failed = self.run_in(folder, "linked.json", {"title": "t"})
            self.assertIn("this name is taken", failed.stderr)
            self.assertEqual(json.loads((Path(folder) / "linked.html").read_text()), {"title": "t"})
            # A PNG name that is an image of the report: nothing is written, not even the page.
            shot = Path(folder) / "shots.png"
            shot.write_bytes(PNG)
            item = {"title": "c", "images": [{"src": "shots.png"}]}
            path, failed = self.run_in(folder, "shots.json", {"title": "t", "sections": [{"title": "s", "items": [item]}]},
                                       "--png")
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("this name is taken", failed.stderr)
            self.assertEqual(shot.read_bytes(), PNG)
            self.assertFalse(path.with_suffix(".html").exists())

    def test_output_never_replaces_a_link_or_a_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            shot = Path(folder) / "shot.png"
            shot.write_bytes(PNG)
            os.symlink(shot, Path(folder) / "report.html")
            os.mkdir(Path(folder) / "other.html")
            for name in ("report.json", "other.json"):
                _, failed = self.run_in(folder, name, {"title": "t"})
                self.assertIn("this name is taken", failed.stderr)
            self.assertEqual((shot.read_bytes(), (Path(folder) / "report.html").is_symlink()), (PNG, True))

    def test_output_takes_the_place_of_the_last_page_with_the_usual_mode(self):
        with tempfile.TemporaryDirectory() as folder:
            old = Path(folder) / "report.html"
            old.write_text("the last page")
            before = os.umask(0o077)
            try:
                module.Output(folder, "report.html", []).write(b"page")
            finally:
                os.umask(before)
            self.assertEqual((old.read_bytes(), old.stat().st_mode & 0o777), (b"page", 0o600))
            self.assertEqual([entry.name for entry in Path(folder).iterdir()], ["report.html"])
            with self.assertRaisesRegex(module.ReportError, "cannot write"):
                module.Output(Path(folder) / "none", "out.html", [])

    def test_a_report_opened_through_a_link_gets_its_page_beside_the_link(self):
        with tempfile.TemporaryDirectory() as folder:
            given, real = Path(folder) / "given", Path(folder) / "real"
            given.mkdir()
            real.mkdir()
            (real / "shot.png").write_bytes(PNG)
            (real / "report.json").write_text(json.dumps(
                {"title": "t", "sections": [{"title": "s", "images": [{"src": "shot.png"}]}]}))
            (given / "alias.json").symlink_to(real / "report.json")
            done = subprocess.run([sys.executable, "-I", str(SOURCE), str(given / "alias.json")],
                                  capture_output=True, text=True)
            self.assertEqual(done.stdout.strip(), str(given.resolve() / "alias.html"))
            self.assertIn("data:image/png;base64,", (given / "alias.html").read_text())
            self.assertEqual(sorted(entry.name for entry in real.iterdir()), ["report.json", "shot.png"])

    def test_a_name_that_cannot_be_checked_is_not_free(self):
        with tempfile.TemporaryDirectory() as folder:
            kept = module.os.stat

            def denied(path, **options):
                if "dir_fd" in options:
                    raise PermissionError(13, "Permission denied")
                return kept(path, **options)

            module.os.stat = denied
            try:
                with self.assertRaisesRegex(module.ReportError, "cannot check .*: Permission denied"):
                    module.Output(folder, "report.html", [])
            finally:
                module.os.stat = kept
            # A folder path that cannot be followed is an error too, not a guess at the folder.
            (Path(folder) / "loop").symlink_to("loop")
            with self.assertRaisesRegex(module.ReportError, "cannot follow"):
                module.real_folder(Path(folder) / "loop" / "..")
            with self.assertRaisesRegex(module.ReportError, "cannot follow"):
                module.real_folder(Path(folder) / "none")

    def test_a_bad_report_leaves_the_last_page_as_it_was(self):
        with tempfile.TemporaryDirectory() as folder:
            report, old = Path(folder) / "report.json", Path(folder) / "report.html"
            old.write_text("the last page")
            report.write_text('{"title": "t", "summary": "\\ud83d"}')
            failed = subprocess.run([sys.executable, "-I", str(SOURCE), str(report)], capture_output=True, text=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("report.summary: holds half of a character pair", failed.stderr)
            self.assertEqual(old.read_text(), "the last page")

    def test_check_finds_image_problems_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "report.json"
            for src in ("https://example.com/shot.png", "missing.png"):
                report.write_text(json.dumps({"title": "t", "sections": [{"title": "s", "images": [{"src": src}]}]}))
                failed = subprocess.run([sys.executable, "-I", str(SOURCE), "--check", str(report)],
                                        capture_output=True, text=True)
                self.assertNotEqual(failed.returncode, 0, src)
                self.assertIn(f"render.py: image {src}", failed.stderr)
            report.write_text(json.dumps({"title": "t"}))
            done = subprocess.run([sys.executable, "-I", str(SOURCE), "--check", str(report)], capture_output=True, text=True)
            self.assertEqual(done.stdout.strip(), "ok")
            self.assertEqual([entry.name for entry in Path(folder).iterdir()], ["report.json"])

    def test_png_height_comes_from_the_page_and_not_from_report_text(self):
        calls = []

        def browser(binary, page, *args):
            calls.append(args)
            for arg in args:
                if arg.startswith("--screenshot="):
                    Path(arg.split("=", 1)[1]).write_bytes(PNG)
            return '<html><head><title>data-height="100"</title></head><body data-height="900"><p>x</p></body></html>'

        kept = module.find_chrome, module.chrome
        module.find_chrome, module.chrome = (lambda: "browser"), browser
        try:
            self.assertEqual(module.png_bytes("<html><body></body></html>", 760), PNG)
        finally:
            module.find_chrome, module.chrome = kept
        self.assertIn("--window-size=760,900", calls[1])


if __name__ == "__main__":
    unittest.main()
