#!/usr/bin/env python3
"""Render a report JSON file as a self-contained page, a PNG of it, or plain text.

  render.py <report.json>                    write <report>.html beside the report and print its path
  render.py --png <report.json>              also write <report>.png and print both paths
  render.py --text <report.json>             print the report as text
  render.py --check <report.json>            check the report and its images, and write nothing

The schema is in references/schema.md. Runs on Python 3.9 with the standard library.
"""

import argparse
import base64
import hashlib
import html
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

TONES = ("success", "warning", "destructive", "info", "primary", "muted")
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_PNG_HEIGHT = 16000
CHROMES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "google-chrome-stable", "google-chrome", "chromium", "chromium-browser",
)


class ReportError(Exception):
    pass


# --- Schema -----------------------------------------------------------------

STR, TONE, BOOL, INT = "text", "tone", "true or false", "whole number"


def obj(required=(), **keys):
    return ("object", keys, tuple(required))


def many(spec):
    return ("list", spec)


def either(*specs):
    return ("either", specs)


COPY = obj(("text",), label=STR, text=STR)
CODE = obj(("text",), label=STR, lang=STR, text=STR)
IMAGE = obj(("src",), src=STR, caption=STR)
FACT = obj(("label", "value"), label=STR, value=STR, link=STR, copy=BOOL, tone=TONE)
ITEM = obj(
    ("title",), n=STR, title=STR, tag=STR, tone=TONE, where=STR, link=STR, meta=many(STR), text=STR,
    fields=many(obj(("text",), label=STR, text=STR)), code=many(CODE), copy=many(COPY), images=many(IMAGE),
    collapsed=BOOL,
)
SECTION = obj(
    ("title",), title=STR, note=STR, collapsed=BOOL, count=BOOL, empty=STR, text=STR, items=many(ITEM),
    table=obj(("columns", "rows"), columns=many(STR), rows=many(many(either(STR, obj(("text",), text=STR, tone=TONE))))),
    list=many(either(STR, obj(("text",), label=STR, text=STR, tone=TONE))),
    steps=many(obj(("label",), label=STR, tone=TONE, note=STR)), facts=many(FACT), images=many(IMAGE),
)
REPORT = obj(
    ("title",), title=STR, subtitle=STR, pr_url=STR, source_url=STR, summary=STR,
    verdict=obj(("label",), label=STR, tone=TONE),
    needs=many(obj(
        ("title",), title=STR, text=STR,
        options=many(either(STR, obj(("label",), label=STR, reply=STR))), recommended=INT, copy=many(COPY),
    )),
    stats=many(obj(("label",), label=STR, value=STR, tone=TONE, note=STR, progress=many(INT))),
    facts=many(FACT), sections=many(SECTION),
)


def unkept(text):
    """Name what a page or a file cannot keep in this text, or return nothing."""
    if "\0" in text:
        return "a NUL character"
    try:
        text.encode("utf-8")
    except UnicodeError:
        return "half of a character pair (a lone surrogate escape)"
    return None


def scalar_problems(value, spec, path):
    if spec == TONE:
        return [] if value in TONES else [f"{path}: unknown tone {value!r}; use one of {', '.join(TONES)}"]
    kinds = {STR: (str, int, float), BOOL: (bool,), INT: (int,)}[spec]
    ok = isinstance(value, kinds) and (spec == BOOL or not isinstance(value, bool))
    bad = unkept(value) if ok and isinstance(value, str) else None
    if bad:
        return [f"{path}: holds {bad}, which a page cannot keep; remove it"]
    return [] if ok else [f"{path}: must be {'a ' if spec == INT else ''}{spec}"]


def list_problems(value, spec, path):
    if not isinstance(value, list):
        return [f"{path}: must be a list"]
    return [line for n, entry in enumerate(value) for line in problems(entry, spec[1], f"{path}[{n}]")]


def either_problems(value, spec, path):
    results = [problems(value, option, path) for option in spec[1]]
    if any(not found for found in results):
        return []
    if isinstance(value, dict):
        return results[-1]
    return results[0] if isinstance(value, str) else [f"{path}: must be text or an object"]


def object_problems(value, spec, path):
    keys, required = spec[1], spec[2]
    if not isinstance(value, dict):
        return [f"{path}: must be an object"]
    found = [f"{path}: unknown key {key!r}; allowed: {', '.join(sorted(keys))}" for key in value if key not in keys]
    found += [f"{path}: missing {key!r}" for key in required if key not in value]
    for key in value:
        if key in keys:
            found += problems(value[key], keys[key], f"{path}.{key}")
    return found


SHAPES = {"list": list_problems, "either": either_problems, "object": object_problems}


def problems(value, spec, path):
    """Return every place where value does not match spec, as 'path: problem' lines."""
    if isinstance(spec, str):
        return scalar_problems(value, spec, path)
    return SHAPES[spec[0]](value, spec, path)


def whole(value):
    return isinstance(value, int) and not isinstance(value, bool)


# The two rules below read values. A value with the wrong type is skipped: the shape check names it.

def stat_problems(stat, path):
    progress = stat.get("progress")
    if progress is None:
        return [] if "value" in stat else [f"{path}: needs 'value' or 'progress'"]
    if not isinstance(progress, list) or not all(whole(entry) for entry in progress):
        return []
    ok = len(progress) == 2 and progress[1] > 0 and 0 <= progress[0] <= progress[1]
    return [] if ok else [f"{path}.progress: must be [done, total] with 0 <= done <= total and total > 0"]


def need_problems(need, path):
    pick, options = need.get("recommended"), need.get("options", [])
    if not whole(pick) or not isinstance(options, list) or 0 <= pick < len(options):
        return []
    return [f"{path}.recommended: must be the position of an option, from 0"]


def each(report, key):
    """Return the path and the entry of every object in a top-level list, whatever else is wrong."""
    found = report.get(key) if isinstance(report, dict) else None
    entries = enumerate(found if isinstance(found, list) else [])
    return [(f"report.{key}[{n}]", entry) for n, entry in entries if isinstance(entry, dict)]


def validate(report):
    """Raise ReportError with every problem in the report."""
    found = problems(report, REPORT, "report")
    found += [line for path, stat in each(report, "stats") for line in stat_problems(stat, path)]
    found += [line for path, need in each(report, "needs") for line in need_problems(need, path)]
    if found:
        raise ReportError("\n".join(found))


# --- Text to HTML -----------------------------------------------------------

def esc(value):
    return html.escape(str(value), quote=True)


def attr(value):
    """Escape text for an attribute. A browser reads a bare carriage return as a newline, so it becomes a reference."""
    return esc(value).replace("\r", "&#13;")


LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)|(https?://[^\s<>\"']*[^\s<>\"'.,;:!?)\]*])")


def linked(text):
    """Escape text and turn [label](url) and bare links into anchors."""
    out, last = [], 0
    for match in LINK.finditer(text):
        url = match.group(2) or match.group(3)
        out.append(esc(text[last:match.start()]))
        out.append(f'<a href="{esc(url).replace("*", "%2A")}">{esc(match.group(1) or url)}</a>')
        last = match.end()
    return "".join(out) + esc(text[last:])


def inline(value):
    """Escape text, then turn `code`, **bold**, *italic*, [label](url) and bare links into HTML."""
    if value is None:
        return ""
    out = []
    for n, part in enumerate(re.split(r"(`[^`\n]+`)", str(value))):
        if n % 2:
            out.append(f"<code>{esc(part[1:-1])}</code>")
            continue
        part = re.sub(r"\*\*(?!\s)(.+?)(?<!\s)\*\*", r"<b>\1</b>", linked(part))
        out.append(re.sub(r"(?<![\w*])\*(?![\s*])(.+?)(?<![\s*])\*(?![\w*])", r"<i>\1</i>", part))
    return "".join(out)


LIST_LINE = re.compile(r"\s*(?:[-*]|(\d+)[.)])\s+(.*)")


def code_html(text, lang=""):
    if lang == "diff":
        marks = {"+": "add", "-": "del", "@": "hunk"}
        lines = [f'<span class="{marks.get(line[:1], "ctx")}">{esc(line) or " "}</span>' for line in text.split("\n")]
        return f'<pre class="code diff">{"".join(lines)}</pre>'
    return f'<pre class="code">\n{esc(text)}</pre>'


def fence_at(lines, n):
    return n < len(lines) and lines[n].strip().startswith("```")


def take_fence(lines, n):
    end = n + 1
    while end < len(lines) and not fence_at(lines, end):
        end += 1
    return code_html("\n".join(lines[n + 1:end]), lines[n].strip()[3:].strip()), end + 1


def take_list(lines, n):
    found = []
    while n < len(lines) and LIST_LINE.match(lines[n]):
        found.append(LIST_LINE.match(lines[n]))
        n += 1
    tag = "ol" if found[0].group(1) else "ul"
    return f"<{tag}>{''.join(f'<li>{inline(entry.group(2))}</li>' for entry in found)}</{tag}>", n


def take_paragraph(lines, n):
    para = []
    while n < len(lines) and lines[n].strip() and not LIST_LINE.match(lines[n]) and not fence_at(lines, n):
        para.append(inline(lines[n].strip()))
        n += 1
    return f"<p>{'<br>'.join(para)}</p>", n


def block(value):
    """Turn text with paragraphs, lists and fenced code into HTML. One newline is a line break."""
    if value is None:
        return ""
    lines, out, n = str(value).replace("\r\n", "\n").split("\n"), [], 0
    while n < len(lines):
        if not lines[n].strip():
            n += 1
            continue
        take = take_fence if fence_at(lines, n) else take_list if LIST_LINE.match(lines[n]) else take_paragraph
        part, n = take(lines, n)
        out.append(part)
    return "".join(out)


# --- Images -----------------------------------------------------------------

def image_type(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def image_path(src, base):
    """Return the local file of an image. A page that loads an image from elsewhere can lose it."""
    src = str(src)
    if re.match(r"data:|[a-z][a-z0-9+.-]*://", src, re.I):
        raise ReportError(f"image {src[:80]}: must be a local file; save it first")
    path = Path(os.path.expanduser(src))
    return path if path.is_absolute() else base / path


def image_files(report, base):
    """Return the local file of every image in the report."""
    holders = list(report.get("sections") or [])
    holders += [item for section in holders for item in section.get("items") or []]
    return [image_path(image["src"], base) for holder in holders for image in holder.get("images") or []]


def image_src(src, base):
    """Return the image file as a data URL, so the page needs no other file."""
    src, path = str(src), image_path(src, base)
    try:
        if path.stat().st_size > MAX_IMAGE_BYTES:
            raise ReportError(f"image {src}: larger than {MAX_IMAGE_BYTES // (1024 * 1024)} MB; use a smaller image")
        data = path.read_bytes()
    except OSError as error:
        raise ReportError(f"image {src}: cannot read ({error.strerror or error})")
    kind = image_type(data)
    if not kind:
        raise ReportError(f"image {src}: not a PNG, JPEG, GIF or WebP file")
    return f"data:{kind};base64,{base64.b64encode(data).decode('ascii')}"


# --- Page parts -------------------------------------------------------------

def tone(value, default="muted"):
    return value if value in TONES else default


def wrap(template, value, convert=None):
    """Fill template with the converted value, or return nothing when the report left the value out."""
    if value is None or value == "":
        return ""
    return template.format((convert or inline)(value))


def pill(label, tone_name, cls=""):
    return f'<span class="pill t-{tone(tone_name)}{" " + cls if cls else ""}">{inline(label)}</span>'


def copy_button(text, label=None, cls="copy-btn"):
    """A button that copies `text`. The text rides in an attribute, where a browser keeps every character."""
    name = f' aria-label="Copy {esc(label)}"' if label else ""
    return f'<button type="button" class="{cls}" data-copy data-text="{attr(text)}"{name}>Copy</button>'


def copy_head(entry):
    label = wrap('<span class="label">{}</span>', entry.get("label")) or "<span></span>"
    return f'<div class="copy-head">{label}{copy_button(entry.get("text", ""), entry.get("label"))}</div>'


def copy_block(entry):
    # A browser drops one newline right after <pre>, so the page adds one for it to drop.
    return f'<div class="copy">{copy_head(entry)}<pre class="raw">\n{esc(entry.get("text", ""))}</pre></div>'


def code_block(entry):
    code = code_html(str(entry.get("text", "")), str(entry.get("lang", "")))
    return f'<div class="copy">{copy_head(entry)}{code}</div>'


def web(link):
    return bool(link) and re.match(r"https?://", str(link)) is not None


def line_link(where, report):
    """Build the link for a 'path:line' place from the report's pull request or source address."""
    found = re.match(r"(.+?):(\d+)(?![\w.])", str(where or ""))
    if found and report.get("pr_url"):
        digest = hashlib.sha256(found.group(1).encode()).hexdigest()
        return f"{str(report['pr_url']).rstrip('/')}/files#diff-{digest}R{found.group(2)}"
    if found and report.get("source_url"):
        return f"{str(report['source_url']).rstrip('/')}/{quote(found.group(1))}#L{found.group(2)}"
    return None


def where_html(where, link, report):
    """Show the place of a card. A card with a link and no place shows the link itself."""
    link = link or line_link(where, report)
    shown = where or (re.sub(r"^https?://", "", str(link)) if web(link) else "")
    if not shown:
        return ""
    label = f"<code>{esc(shown)}</code>"
    if web(link):
        label = f'<a href="{esc(link)}">{label}</a>'
    return f'<div class="where">{label}</div>'


def figure_html(image, base):
    caption = wrap("<figcaption>{}</figcaption>", image.get("caption"))
    alt = esc(image.get("caption", ""))
    return f'<figure><img src="{esc(image_src(image["src"], base))}" alt="{alt}">{caption}</figure>'


def images_html(images, base):
    if not images:
        return ""
    return f'<div class="shots">{"".join(figure_html(image, base) for image in images)}</div>'


def fact_html(fact):
    text = fact.get("value", "")
    if web(fact.get("link")):
        # The value is plain text here: a link inside it would nest in this link and take the click.
        value = f'<a href="{esc(fact["link"])}">{esc(text)}</a>'
        value += copy_button(text, fact.get("label"), "copy-btn small") if fact.get("copy") else ""
    elif fact.get("copy"):
        value = (f'<button type="button" class="fact-copy" data-copy data-text="{attr(text)}" '
                 f'title="Copy">{inline(text)}</button>')
    else:
        value = inline(text)
    cls = wrap(' class="t-{}"', fact.get("tone"), tone)
    return f'<div><dt>{inline(fact.get("label"))}</dt><dd{cls}>{value}</dd></div>'


def facts_html(facts):
    return f'<dl class="facts">{"".join(fact_html(fact) for fact in facts)}</dl>' if facts else ""


def field_html(field):
    label = wrap('<div class="label">{}</div>', field.get("label"))
    return f'<div class="field">{label}<div class="md">{block(field.get("text"))}</div></div>'


def card_body(item, report, base):
    meta = "".join(pill(entry, "muted") for entry in item.get("meta") or [])
    return "".join([
        where_html(item.get("where"), item.get("link"), report),
        wrap('<div class="meta">{}</div>', meta, str),
        wrap('<div class="md">{}</div>', item.get("text"), block),
        "".join(field_html(field) for field in item.get("fields") or []),
        "".join(code_block(entry) for entry in item.get("code") or []),
        images_html(item.get("images"), base),
        "".join(copy_block(entry) for entry in item.get("copy") or []),
    ])


def card_html(item, report, base):
    name = tone(item.get("tone"), "info")
    number = wrap('<span class="n">{}</span>', item.get("n"), esc)
    tag = pill(item["tag"], name) if item.get("tag") else ""
    top = f'<div class="card-title">{number}<span>{inline(item.get("title"))}</span></div>{tag}'
    body = card_body(item, report, base)
    if item.get("collapsed") and body:
        return (f'<details class="card t-{name}"><summary class="card-top">{top}</summary>'
                f'<div class="card-body">{body}</div></details>')
    return f'<article class="card t-{name}"><div class="card-top">{top}</div>{body}</article>'


def cell_html(cell):
    if not isinstance(cell, dict):
        return inline(cell)
    return pill(cell.get("text", ""), cell["tone"]) if cell.get("tone") else inline(cell.get("text", ""))


def tag_counts(items):
    """Count the cards per tag, in first-seen order, when a section mixes tags."""
    counts = {}
    for item in items:
        if item.get("tag"):
            key = (str(item["tag"]), tone(item.get("tone"), "info"))
            counts[key] = counts.get(key, 0) + 1
    if len(counts) < 2:
        return ""
    return "".join(pill(f"{count} {label}", name, "mini") for (label, name), count in counts.items())


def step_html(step):
    note = wrap('<div class="step-note md">{}</div>', step.get("note"), block)
    return (f'<li class="t-{tone(step.get("tone"))}"><span class="dot"></span>'
            f'<div><div class="step-label">{inline(step.get("label"))}</div>{note}</div></li>')


def steps_html(steps):
    return f'<ol class="steps">{"".join(step_html(step) for step in steps)}</ol>' if steps else ""


def cards_html(section, report, base):
    items = section.get("items")
    if items is None:
        return ""
    if not items:
        return f'<div class="empty">{inline(section.get("empty", "None."))}</div>'
    return '<div class="cards">' + "".join(card_html(item, report, base) for item in items) + "</div>"


def table_html(table):
    if not table:
        return ""
    head = "".join(f"<th>{inline(column)}</th>" for column in table.get("columns", []))
    rows = "".join("<tr>" + "".join(f"<td>{cell_html(cell)}</td>" for cell in row) + "</tr>"
                   for row in table.get("rows", []))
    return f'<div class="tbl"><table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>'


def row_html(entry):
    if not isinstance(entry, dict):
        return f'<li><div class="md">{block(entry)}</div></li>'
    dot = wrap('<span class="dot t-{}"></span>', entry.get("tone"), tone)
    label = wrap("<b>{}</b>", entry.get("label"))
    return f'<li>{dot}<div class="md">{label}{block(entry.get("text"))}</div></li>'


def rows_html(entries):
    return f'<ul class="rows">{"".join(row_html(entry) for entry in entries)}</ul>' if entries else ""


def section_html(section, report, base):
    items = section.get("items")
    count = ""
    if items is not None and section.get("count", True):
        count = f'<span class="count">{len(items)}</span>{tag_counts(items)}'
    body = "".join([
        wrap('<div class="note md">{}</div>', section.get("note"), block),
        wrap('<div class="md prose">{}</div>', section.get("text"), block),
        facts_html(section.get("facts")),
        steps_html(section.get("steps")),
        cards_html(section, report, base),
        table_html(section.get("table")),
        rows_html(section.get("list")),
        images_html(section.get("images"), base),
    ])
    opened = "" if section.get("collapsed") else " open"
    return (f'<details class="sec"{opened}><summary><h2>{inline(section.get("title"))}</h2>{count}</summary>'
            f'<div class="sec-body">{body}</div></details>')


def option_parts(option):
    """Return the label of an option and the text a click on it copies."""
    if isinstance(option, dict):
        return option.get("label"), option.get("reply", option.get("label"))
    return option, option


def option_html(option, best):
    label, reply = option_parts(option)
    mark = '<span class="rec">Recommended</span>' if best else ""
    return (f'<button type="button" class="option{" best" if best else ""}" data-copy data-text="{attr(reply)}" '
            f'title="Copy this answer"><span>{inline(label)}</span>{mark}</button>')


def need_html(n, need):
    chips = "".join(option_html(option, position == need.get("recommended"))
                    for position, option in enumerate(need.get("options") or []))
    return "".join([
        f'<li><div class="need-title"><span class="n">{n}</span><span>{inline(need.get("title"))}</span></div>',
        wrap('<div class="md">{}</div>', need.get("text"), block),
        wrap('<div class="options">{}</div>', chips, str),
        "".join(copy_block(entry) for entry in need.get("copy") or []),
        "</li>",
    ])


def needs_html(needs):
    if not needs:
        return ""
    rows = "".join(need_html(n, need) for n, need in enumerate(needs, 1))
    return f'<section class="needs"><h2>Needs you<span class="count">{len(needs)}</span></h2><ol>{rows}</ol></section>'


def stat_value(stat):
    progress = stat.get("progress")
    return stat.get("value", f"{progress[0]}/{progress[1]}" if progress else "")


def stat_html(stat):
    cls = wrap(" t-{}", stat.get("tone"), tone)
    progress = stat.get("progress")
    bar = ""
    if progress:
        bar = f'<div class="bar"><span style="width:{round(100 * progress[0] / progress[1], 1)}%"></span></div>'
    note = wrap('<div class="stat-note">{}</div>', stat.get("note"))
    return (f'<div class="stat{cls}"><div class="k">{inline(stat.get("label"))}</div>'
            f'<div class="v">{inline(stat_value(stat))}</div>{bar}{note}</div>')


def stats_html(stats):
    return f'<div class="stats">{"".join(stat_html(stat) for stat in stats)}</div>' if stats else ""


def head_html(report):
    verdict = report.get("verdict")
    badge = pill(verdict.get("label", ""), verdict.get("tone"), "verdict") if verdict else ""
    sub = wrap('<div class="sub">{}</div>', report.get("subtitle"))
    return f'<div class="head"><div class="head-text"><h1>{inline(report.get("title"))}</h1>{sub}</div>{badge}</div>'


def render(report, base=Path("."), theme=None):
    """Return the page for a validated report. `theme` forces light or dark outside T3."""
    body = "".join([
        head_html(report),
        wrap('<div class="summary md">{}</div>', report.get("summary"), block),
        needs_html(report.get("needs")),
        stats_html(report.get("stats")),
        facts_html(report.get("facts")),
        "".join(section_html(section, report, base) for section in report.get("sections") or []),
    ])
    forced = f' data-theme="{theme}"' if theme in ("light", "dark") else ""
    return (
        f'<!doctype html><html lang="en"{forced}><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{esc(report.get("title", "Report"))}</title><style>{CSS}</style></head><body>'
        f'<main class="rp">{body}</main><script>{JS}</script></body></html>'
    )


# --- Plain text -------------------------------------------------------------

def also(template, value):
    """Fill template with value, or return nothing when the report left the value out."""
    return template.format(value) if value not in (None, "") else ""


def text_copy(entry, indent=""):
    lines = str(entry.get("text", "")).split("\n")
    return f"{indent}**{entry.get('label', 'Copy')}:**\n" + "\n".join(f"{indent}> {line}" for line in lines)


def text_image(image, lead=""):
    return f"{lead}Image: {image.get('src')}" + also(" ({})", image.get("caption"))


def text_facts(facts):
    return " · ".join(f"{fact.get('label')}: {fact.get('value')}" for fact in facts)


def text_need(n, need):
    labels, replies = [], []
    for position, option in enumerate(need.get("options") or []):
        label, reply = option_parts(option)
        labels.append(f"{label} (recommended)" if position == need.get("recommended") else str(label))
        replies.append(f"   Reply for {label}: {reply}" if reply != label else "")
    out = [f"{n}. {need.get('title', '')}" + also(" {}", need.get("text")), also("   Options: {}", " | ".join(labels))]
    out.extend(replies)
    out.extend(text_copy(entry, "   ") for entry in need.get("copy") or [])
    return [line for line in out if line]


def text_code(entry):
    return also("**{}:**\n", entry.get("label")) + f"```{entry.get('lang', '')}\n{entry.get('text', '')}\n```"


def text_card(item):
    head = " · ".join(str(part) for part in (item.get("n"), item.get("title"), item.get("tag")) if part is not None)
    where = item.get("where")
    out = [
        f"## {head}",
        also("**Where:** {}", where) + also(" ({})" if where else "**Link:** {}", item.get("link")),
        " · ".join(str(entry) for entry in item.get("meta") or []),
        also("{}", item.get("text")),
    ]
    out.extend(also("**{}:** ", field.get("label")) + str(field.get("text", "")) for field in item.get("fields") or [])
    out.extend(text_code(entry) for entry in item.get("code") or [])
    out.extend(text_image(image) for image in item.get("images") or [])
    out.extend(text_copy(entry) for entry in item.get("copy") or [])
    return "\n".join(line for line in out if line)


def text_table(table):
    if not table:
        return []
    columns = table.get("columns", [])
    out = ["| " + " | ".join(str(column) for column in columns) + " |", "|" + " --- |" * len(columns)]
    for row in table.get("rows", []):
        cells = [str(cell.get("text", "")) if isinstance(cell, dict) else str(cell) for cell in row]
        out.append("| " + " | ".join(cells) + " |")
    return out


def text_row(entry):
    if not isinstance(entry, dict):
        return f"- {entry}"
    return "- " + also("**{}** ", entry.get("label")) + str(entry.get("text", ""))


def text_cards(section):
    items = section.get("items")
    if items is None:
        return []
    return ["\n" + text_card(item) for item in items] or [str(section.get("empty", "None."))]


def text_section(section):
    items = section.get("items")
    count = f" ({len(items)})" if items is not None and section.get("count", True) else ""
    out = [f"\n**{section.get('title', '')}{count}**", also("{}", section.get("note")), also("{}", section.get("text"))]
    out.append(text_facts(section.get("facts") or []))
    out.extend(f"- {step.get('label')}" + also(": {}", step.get("note")) for step in section.get("steps") or [])
    out.extend(text_cards(section))
    out.extend(text_table(section.get("table")))
    out.extend(text_row(entry) for entry in section.get("list") or [])
    out.extend(text_image(image, "- ") for image in section.get("images") or [])
    return [line for line in out if line]


def text_report(report):
    """Return the report as plain text with light Markdown, for sessions that cannot show a page."""
    verdict = report.get("verdict") or {}
    out = [" · ".join(str(part) for part in (report.get("title"), verdict.get("label")) if part)]
    out += [also("{}", report.get("subtitle")), also("PR: {}", report.get("pr_url")),
            also("Source: {}", report.get("source_url")), also("{}", report.get("summary"))]
    out.append("\n**Needs you**" if report.get("needs") else "")
    for n, need in enumerate(report.get("needs") or [], 1):
        out.extend(text_need(n, need))
    stats = [f"{stat.get('label')}: {stat_value(stat)}" + also(" ({})", stat.get("note"))
             for stat in report.get("stats") or []]
    out += [also("\n{}", " · ".join(stats)), text_facts(report.get("facts") or [])]
    for section in report.get("sections") or []:
        out.extend(text_section(section))
    return "\n".join(line for line in out if line) + "\n"


# --- Output -----------------------------------------------------------------

# A folder handle that needs only the right to enter the folder, where the system has one.
FOLDER = os.O_DIRECTORY | getattr(os, "O_SEARCH", getattr(os, "O_PATH", os.O_RDONLY))


class Output:
    """One output file in the folder of the report.

    The folder is opened once, and the check and the write both go through that handle. The write
    goes to a new file in the folder and then takes the name in one step, so a half-written file
    never shows. The name must be free or hold a plain file from an earlier run: the run never
    replaces the report, an image of the report, a link or a folder.
    """

    def __init__(self, folder, name, kept):
        self.path, self.name = Path(folder) / name, name
        try:
            self.folder = os.open(str(folder), FOLDER)
        except OSError as error:
            raise ReportError(f"cannot write {self.path}: {error.strerror or error}")
        try:
            taken = self.taken(kept)
        except OSError as error:
            os.close(self.folder)
            raise ReportError(f"cannot check {self.path}: {error.strerror or error}")
        if taken:
            os.close(self.folder)
            raise ReportError(f"{self.path}: this name is taken by the report, one of its images, a link or a folder; "
                              "rename the report file")

    def taken(self, kept):
        """Tell if the name holds something the run must not replace. Only a missing name is free."""
        try:
            here = os.stat(self.name, dir_fd=self.folder, follow_symlinks=False)
        except FileNotFoundError:
            return False
        return not stat.S_ISREG(here.st_mode) or any(os.path.samestat(here, os.stat(str(entry))) for entry in kept)

    def write(self, data):
        """Put data in place, once. The file gets the usual mode for a new file."""
        staged = f".report-page-{os.getpid()}-{secrets.token_hex(4)}.part"
        try:
            handle = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666, dir_fd=self.folder)
            try:
                with os.fdopen(handle, "wb") as file:
                    file.write(data)
                os.replace(staged, self.name, src_dir_fd=self.folder, dst_dir_fd=self.folder)
            except OSError:
                os.unlink(staged, dir_fd=self.folder)
                raise
        except OSError as error:
            raise ReportError(f"cannot write {self.path}: {error.strerror or error}")
        finally:
            os.close(self.folder)


# --- PNG --------------------------------------------------------------------

MEASURE = ("<script>addEventListener('load',function(){document.body.dataset.height="
           "Math.ceil(document.documentElement.getBoundingClientRect().height)})</script></body>")


def find_chrome():
    configured = os.environ.get("CHROME")
    for candidate in ([configured] if configured else []) + list(CHROMES):
        path = candidate if os.path.isabs(candidate) else shutil.which(candidate)
        if path and os.access(path, os.X_OK):
            return path
    raise ReportError("--png needs Chrome, Chromium, Edge or Brave; set CHROME to its path")


def chrome(binary, page, *args):
    command = [binary, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
               "--virtual-time-budget=4000", *args, page.as_uri()]
    try:
        return subprocess.run(command, check=True, capture_output=True, text=True, timeout=120).stdout
    except (OSError, subprocess.SubprocessError) as error:
        raise ReportError(f"--png: the browser failed ({error})")


def png_bytes(page_html, width):
    """Return a 2x PNG of the whole page. The page is measured first, so nothing is cut off."""
    binary = find_chrome()
    with tempfile.TemporaryDirectory() as folder:
        page = Path(folder) / "page.html"
        page.write_text(page_html.replace("</body>", MEASURE), encoding="utf-8")
        found = re.search(r'<body[^>]*\sdata-height="(\d+)"', chrome(binary, page, f"--window-size={width},2000", "--dump-dom"))
        if not found:
            raise ReportError("--png: could not measure the page")
        height = min(int(found.group(1)), MAX_PNG_HEIGHT)
        page.write_text(page_html, encoding="utf-8")
        staged = Path(folder) / "page.png"
        chrome(binary, page, f"--window-size={width},{height}", "--force-device-scale-factor=2",
               f"--screenshot={staged}")
        data = staged.read_bytes() if staged.is_file() else b""
        if image_type(data) != "image/png":
            raise ReportError("--png: the browser did not write the image")
        return data


# --- Styles and script ------------------------------------------------------

LIGHT = {
    "--background": "#fcfcfc", "--foreground": "#27272a", "--muted-foreground": "#71717b", "--card": "#ffffff",
    "--secondary": "#f4f4f5", "--border": "#e4e4e7", "--ring": "#1b4ed8", "--primary": "#1b4ed8",
    "--destructive": "#fb2c36", "--destructive-foreground": "#c10007", "--warning": "#fe9a00",
    "--warning-foreground": "#bb4d00", "--success": "#10b981", "--success-foreground": "#047857",
    "--info": "#3b82f6", "--info-foreground": "#1d4ed8", "--code-background": "#f4f4f5",
}
DARK = {
    "--background": "#0a0a0a", "--foreground": "#f5f5f5", "--muted-foreground": "#8f8f8f", "--card": "#111111",
    "--secondary": "#1a1a1a", "--border": "#262626", "--ring": "#346bf1", "--primary": "#346bf1",
    "--destructive": "#fb414a", "--destructive-foreground": "#ff6467", "--warning": "#fe9a00",
    "--warning-foreground": "#ffb900", "--success": "#10b981", "--success-foreground": "#34d399",
    "--info": "#3b82f6", "--info-foreground": "#60a5fa", "--code-background": "#161616",
}
SHARED = {
    "--radius": "0.625rem",
    "--font-sans": '-apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif',
    "--font-mono": '"SF Mono", "SFMono-Regular", Menlo, Consolas, "Liberation Mono", monospace',
}


def rule(selector, values, scheme=None):
    extra = f"color-scheme:{scheme};" if scheme else ""
    return f"{selector}{{{extra}{''.join(f'{key}:{value};' for key, value in values.items())}}}"


# T3 puts a #t3-theme style in the page it shows inline. Without it the page is open on its own,
# so it brings its own colors, background and margins.
ALONE = "html:not(:has(#t3-theme))"
THEME_CSS = (
    rule(ALONE, dict(SHARED, **LIGHT), "light")
    + f"@media (prefers-color-scheme: dark){{{rule(ALONE + ':not([data-theme=light])', DARK, 'dark')}}}"
    + rule(ALONE + "[data-theme=dark]", DARK, "dark")
    + ALONE + "{background:var(--background);color:var(--foreground);font-family:var(--font-sans);"
    "font-size:14px;line-height:1.5;-webkit-font-smoothing:antialiased;padding:24px 16px}"
    + ALONE + " body{margin:0}" + ALONE + " .rp{max-width:728px;margin:0 auto}"
)

CSS = THEME_CSS + """
.rp{display:flex;flex-direction:column;gap:18px;font-size:14px;line-height:1.5;color:var(--foreground);overflow-wrap:anywhere}
.rp *{box-sizing:border-box}
.rp a{color:var(--info-foreground);text-decoration:none}
.rp a:hover{text-decoration:underline}
.rp code{font-family:var(--font-mono);font-size:.9em;background:var(--code-background);padding:1px 5px;border-radius:4px}
.rp h1,.rp h2,.rp p,.rp ol,.rp ul,.rp dl,.rp dd,.rp figure,.rp pre{margin:0}
.t-success{--ink:var(--success-foreground);--mark:var(--success)}
.t-warning{--ink:var(--warning-foreground);--mark:var(--warning)}
.t-destructive{--ink:var(--destructive-foreground);--mark:var(--destructive)}
.t-info{--ink:var(--info-foreground);--mark:var(--info)}
.t-primary{--ink:color-mix(in srgb,var(--primary) 72%,var(--foreground));--mark:var(--primary)}
.t-muted{--ink:var(--muted-foreground);--mark:color-mix(in srgb,var(--muted-foreground) 60%,transparent)}
.md p+p,.md p+ul,.md p+ol,.md ul+p,.md ol+p,.md pre+p,.md p+pre{margin-top:6px}
.md ul,.md ol{padding-left:20px}
.md li+li{margin-top:2px}
.label{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted-foreground);font-weight:650}
.head{display:flex;flex-wrap:wrap;align-items:flex-start;justify-content:space-between;gap:8px 16px}
.head-text{min-width:0;flex:1 1 280px}
.rp h1{font-size:19px;line-height:1.3;font-weight:650;letter-spacing:-.01em}
.sub{color:var(--muted-foreground);font-size:13px;margin-top:3px}
.summary{font-size:15px;line-height:1.55;margin-top:-6px}
.pill{display:inline-flex;align-items:center;gap:6px;border-radius:999px;padding:2px 9px;font-size:12px;font-weight:600;
  line-height:1.5;white-space:nowrap;color:var(--ink);background:color-mix(in srgb,var(--mark) 13%,transparent);
  border:1px solid color-mix(in srgb,var(--mark) 38%,transparent)}
.pill.verdict{font-size:13px;padding:4px 13px}
.pill.verdict::before{content:"";width:7px;height:7px;border-radius:50%;background:var(--mark)}
.pill.mini{font-size:11px;font-weight:550;padding:0 7px;text-transform:none;letter-spacing:0}
.needs{border:1px solid color-mix(in srgb,var(--primary) 45%,var(--border));border-left:3px solid var(--primary);
  border-radius:var(--radius);padding:14px 16px;background:color-mix(in srgb,var(--primary) 11%,var(--card))}
.needs h2,.sec>summary h2{font-size:12px;text-transform:uppercase;letter-spacing:.07em;font-weight:700}
.needs h2{font-size:13px;color:color-mix(in srgb,var(--primary) 72%,var(--foreground));display:flex;align-items:center;
  gap:8px}
.count{font-weight:600;font-size:11px;color:color-mix(in srgb,var(--foreground) 72%,transparent);
  background:var(--secondary);border-radius:999px;padding:0 7px;letter-spacing:0;line-height:1.6}
.needs ol{list-style:none;padding:0;display:flex;flex-direction:column}
.needs li{padding-top:12px;display:flex;flex-direction:column;gap:8px}
.needs li+li{margin-top:12px;border-top:1px solid color-mix(in srgb,var(--primary) 22%,var(--border))}
.need-title,.card-title{display:flex;gap:8px;font-weight:650;font-size:14.5px;line-height:1.4;min-width:0}
.card-title{flex:1 1 0}
.card-top>.pill{flex:none}
.n{color:var(--muted-foreground);font-weight:600;font-variant-numeric:tabular-nums;flex:none}
.options{display:flex;flex-wrap:wrap;gap:6px}
.rp button{font:inherit;color:inherit;cursor:pointer}
.rp :is(button,summary,a):focus-visible{outline:2px solid var(--ring);outline-offset:2px;border-radius:6px}
.option{display:inline-flex;align-items:center;gap:8px;border-radius:8px;padding:5px 11px;font-size:13px;font-weight:550;
  background:var(--card);border:1px solid var(--border);text-align:left}
.option:hover{border-color:var(--primary)}
.option.best{border-color:var(--primary);background:color-mix(in srgb,var(--primary) 14%,var(--card))}
.rec{font-size:10.5px;text-transform:uppercase;letter-spacing:.05em;font-weight:700;
  color:color-mix(in srgb,var(--primary) 72%,var(--foreground))}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(100px,1fr));gap:8px}
.stat{background:var(--card);border:1px solid var(--border);border-radius:var(--radius);padding:9px 12px;min-width:0}
.stat .k{font-size:11px;color:var(--muted-foreground);text-transform:uppercase;letter-spacing:.05em;font-weight:600}
.stat .v{font-size:15px;font-weight:650;margin-top:1px;color:var(--ink,var(--foreground))}
.stat-note{font-size:12px;color:var(--muted-foreground);margin-top:1px}
.bar{height:4px;border-radius:2px;background:var(--secondary);margin-top:6px;overflow:hidden}
.bar span{display:block;height:100%;border-radius:2px;background:var(--mark,var(--primary))}
.facts{display:flex;flex-wrap:wrap;gap:6px 22px;font-size:13px}
.facts div{display:flex;gap:6px;align-items:baseline;min-width:0}
.facts dt{color:var(--muted-foreground)}
.facts dd{font-weight:550;color:var(--ink,var(--foreground))}
.fact-copy{background:none;border:0;padding:0;font-weight:inherit;border-bottom:1px dashed var(--muted-foreground)}
.sec>summary{list-style:none;display:flex;align-items:center;flex-wrap:wrap;gap:6px 8px;cursor:pointer;
  color:var(--muted-foreground);user-select:none;padding:4px 0}
.sec>summary::-webkit-details-marker,.card>summary::-webkit-details-marker{display:none}
.sec>summary::before,details.card>summary::before{content:"";width:6px;height:6px;flex:none;margin:0 3px 0 1px;
  border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;transform:rotate(-45deg);
  transition:transform .12s}
.sec[open]>summary::before,details.card[open]>summary::before{transform:rotate(45deg)}
.sec-body{display:flex;flex-direction:column;gap:10px;margin-top:5px}
.note{font-size:13px;color:var(--muted-foreground)}
.cards{display:flex;flex-direction:column;gap:9px}
.card{background:var(--card);border:1px solid var(--border);border-left:3px solid var(--mark);
  border-radius:var(--radius);padding:13px 16px;display:flex;flex-direction:column;gap:9px}
details.card{display:block}
.card-body{display:flex;flex-direction:column;gap:9px;margin-top:9px}
.card-top{display:flex;gap:10px;align-items:flex-start;justify-content:space-between}
details.card>summary{list-style:none;cursor:pointer;align-items:center;justify-content:flex-start}
details.card>summary::before{color:var(--muted-foreground)}
.where{font-size:12.5px;margin-top:-5px}
.where code{background:none;padding:0;color:var(--muted-foreground)}
.where a code{color:inherit}
.meta{display:flex;flex-wrap:wrap;gap:5px}
.meta .pill{font-weight:500;font-size:11.5px;padding:0 8px}
.field{display:flex;flex-direction:column;gap:2px}
.copy{background:var(--background);border:1px solid var(--border);border-radius:8px;overflow:hidden}
.copy-head{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:5px 6px 5px 12px;
  border-bottom:1px solid var(--border);background:color-mix(in srgb,var(--secondary) 60%,transparent)}
.copy-btn{font-size:12px;font-weight:550;border-radius:6px;padding:3px 10px;border:1px solid var(--border);
  background:var(--card);min-width:62px}
.copy-btn.small{font-size:11px;padding:0 7px;min-width:0;margin-left:7px}
.copy-btn:hover,.fact-copy:hover{border-color:var(--primary)}
.done{color:var(--success-foreground)!important;border-color:var(--success)!important}
.raw{white-space:pre-wrap;font-family:var(--font-sans);font-size:13.5px;padding:9px 12px;user-select:text}
.code{font-family:var(--font-mono);font-size:12.5px;line-height:1.55;padding:9px 12px;overflow-x:auto;white-space:pre;
  background:var(--code-background);border-radius:8px}
.copy .code{border-radius:0}
.md>.code{border:1px solid var(--border)}
.code.diff{display:grid;padding:9px 0}
.diff span{padding:0 12px}
.diff .add{background:color-mix(in srgb,var(--success) 15%,transparent);color:var(--success-foreground)}
.diff .del{background:color-mix(in srgb,var(--destructive) 15%,transparent);color:var(--destructive-foreground)}
.diff .hunk{color:var(--info-foreground)}
.tbl{overflow-x:auto;border:1px solid var(--border);border-radius:var(--radius);background:var(--card)}
.rp table{border-collapse:collapse;width:100%;font-size:13px}
.rp th,.rp td{text-align:left;padding:7px 12px;border-bottom:1px solid var(--border);vertical-align:top}
.rp th{font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted-foreground);font-weight:650;
  background:color-mix(in srgb,var(--secondary) 60%,transparent);white-space:nowrap}
.rp tr:last-child td{border-bottom:0}
.rows{list-style:none;padding:0;border:1px solid var(--border);border-radius:var(--radius);background:var(--card)}
.rows li{display:flex;gap:10px;padding:8px 12px;align-items:baseline}
.rows li+li{border-top:1px solid var(--border)}
.rows b{font-weight:650;margin-right:8px}
.rows .md>p:first-of-type{display:inline}
.dot{width:8px;height:8px;border-radius:50%;background:var(--mark);flex:none;position:relative;top:-1px}
.steps{list-style:none;padding:0;display:flex;flex-direction:column}
.steps li{display:flex;gap:11px;position:relative;padding-bottom:11px}
.steps li:last-child{padding-bottom:0}
.steps .dot{top:6px;box-shadow:0 0 0 3px color-mix(in srgb,var(--mark) 22%,transparent)}
.steps li:not(:last-child)::before{content:"";position:absolute;left:3.5px;top:18px;bottom:-2px;width:1px;background:var(--border)}
.step-label{font-weight:600}
.step-note{font-size:13px;color:var(--muted-foreground)}
.shots{display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end}
.shots figure{min-width:0;max-width:100%}
.shots img{display:block;max-width:100%;max-height:320px;width:auto;height:auto;border-radius:8px;
  border:1px solid var(--border)}
.shots figcaption{font-size:12px;color:var(--muted-foreground);margin-top:4px}
.empty{color:var(--muted-foreground);font-style:italic}
.prose{font-size:14px}
@media (max-width:480px){.card{padding:12px 13px}.needs{padding:12px 13px}.copy-btn:not(.small),.option{min-height:32px}}
"""

# T3 frames the page without clipboard permission, so the old copy command runs first: it only
# needs the click. During that command the copy event carries the text, because a textarea changes
# carriage returns. The async clipboard call and a selection are the fallbacks.
JS = """
(function () {
  var live = document.createElement('div');
  live.setAttribute('role', 'status');
  live.style.cssText = 'position:absolute;top:0;left:0;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)';
  document.body.appendChild(live);
  function legacyCopy(text) {
    var area = document.createElement('textarea'), ok = false, before = document.activeElement;
    var put = function (event) { event.clipboardData.setData('text/plain', text); event.preventDefault(); };
    area.value = text; area.setAttribute('readonly', ''); area.setAttribute('aria-hidden', 'true');
    area.style.cssText = 'position:fixed;top:0;left:0;width:1px;height:1px;opacity:0';
    document.body.appendChild(area);
    document.addEventListener('copy', put);
    try { area.focus({ preventScroll: true }); area.select(); ok = document.execCommand('copy'); } catch (e) {}
    document.removeEventListener('copy', put);
    document.body.removeChild(area);
    if (before && before.focus) before.focus({ preventScroll: true });
    return ok;
  }
  function flash(button, message) {
    var target = button.classList.contains('option') ? button.firstElementChild : button;
    if (button.dataset.busy) return;
    var before = target.innerHTML;
    button.dataset.busy = '1'; button.style.minWidth = button.offsetWidth + 'px';
    button.classList.add('done'); target.textContent = message; live.textContent = message;
    setTimeout(function () { target.innerHTML = before; button.classList.remove('done');
      button.style.minWidth = ''; delete button.dataset.busy; live.textContent = ''; }, 1500);
  }
  document.addEventListener('click', function (event) {
    var button = event.target.closest ? event.target.closest('[data-copy]') : null;
    if (!button) return;
    event.preventDefault();
    var text = button.getAttribute('data-text') || '';
    var raw = button.closest('.copy') ? button.closest('.copy').querySelector('.raw') : null;
    var manual = function () {
      if (raw) { var range = document.createRange(); range.selectNodeContents(raw);
        var selection = window.getSelection(); selection.removeAllRanges(); selection.addRange(range); }
      flash(button, /Mac|iPhone|iPad/.test(navigator.platform) ? 'Press \\u2318C' : 'Press Ctrl+C');
    };
    if (legacyCopy(text)) { flash(button, 'Copied'); return; }
    try { navigator.clipboard.writeText(text).then(function () { flash(button, 'Copied'); }, manual); }
    catch (e) { manual(); }
  });
})();
"""


# --- Command ----------------------------------------------------------------

def real_folder(path):
    """Return the folder a path leads to. A path that cannot be followed stops the run: no guess."""
    try:
        return path.resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise ReportError(f"cannot follow {path}: {getattr(error, 'strerror', None) or error}")


def write_outputs(args, report, base):
    """Write <report>.html, and <report>.png when asked, beside the report path as it was given.

    A report opened through a link gets its outputs beside the link. Its images are still found
    from the folder of the file the link leads to.
    """
    # The page is built first and both names are checked next, so no run stops after a partial write.
    content = render(report, base)
    kept = [args.report] + image_files(report, base)
    folder = real_folder(args.report.parent)
    page = Output(folder, args.report.with_suffix(".html").name, kept)
    png = Output(folder, args.report.with_suffix(".png").name, kept) if args.png else None
    page.write(content.encode("utf-8"))
    print(page.path)
    if png:
        png.write(png_bytes(render(report, base, args.theme), max(320, min(args.width, 1600))))
        print(png.path)


def main():
    parser = argparse.ArgumentParser(description="Render a report JSON file as a page, a PNG or text.")
    parser.add_argument("report", type=Path, help="the report JSON file")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--png", action="store_true", help="also write <report>.png")
    mode.add_argument("--text", action="store_true", help="print the report as text")
    mode.add_argument("--check", action="store_true", help="check the report and its images, and write nothing")
    parser.add_argument("--theme", choices=("dark", "light"), default="dark", help="PNG colors (default: dark)")
    parser.add_argument("--width", type=int, default=760, help="PNG width in CSS pixels (default: 760)")
    args = parser.parse_args()
    try:
        try:
            report = json.loads(args.report.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ReportError(f"cannot read {args.report}: {error}")
        validate(report)
        base = real_folder(args.report).parent
        if args.check:
            render(report, base)
            print("ok")
        elif args.text:
            sys.stdout.write(text_report(report))
        else:
            write_outputs(args, report, base)
    except ReportError as error:
        sys.exit("render.py: " + str(error).replace("\n", "\nrender.py: "))


if __name__ == "__main__":
    main()
