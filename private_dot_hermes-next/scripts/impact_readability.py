"""Hermes nightly experiment. Store only report shape. Never change a template."""
import argparse
from datetime import datetime
import fcntl
from html import escape
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import tempfile
import time
from zoneinfo import ZoneInfo

HOME = Path.home() / ".local/state/kickoff-pilot"
ROOT = HOME / "legibilidade"
ZONE = ZoneInfo("America/Sao_Paulo")
RULES = {
    "tradeoff": "Mostre a perda junto do ganho antes de recomendar a mudança.",
    "proof": "Diga qual prova falta na primeira linha.",
    "decision": "Mostre a decisão antes de explicar como chegou a ela.",
    "duplicate": "Mostre o fato uma vez e preserve as referências.",
    "density": "Agrupe os detalhes depois da decisão, com acesso à prova.",
}
# Fictional comparison fixtures. The numbers never come from the owner's work.
EXAMPLES = {
    "tradeoff": ["Aguardar", "Risco médio", "Cache 800 kB menor", "Abertura 18 ms mais lenta", "30 amostras"],
    "proof": ["Aguardar", "Sem medição da versão anterior", "Risco alto", "Repetir o teste na mesma máquina"],
    "decision": ["Revisar", "A prévia demora 18 ms a mais", "Risco médio", "30 amostras", "Prova no ensaio A"],
    "duplicate": ["Aguardar", "Sem medição", "Sem medição", "Risco alto", "Provas A e B"],
    "density": ["Revisar", "A busca ficou 40 ms mais rápida", "Risco baixo", "30 amostras", "120 ms para 80 ms", "Prova no ensaio B"],
}


class Structure(HTMLParser):
    """Read static text only. Never load a document, run scripts or follow links."""
    def __init__(self):
        super().__init__()
        self.parts = []
        self.ignore = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("head", "script", "style", "template", "noscript", "svg"):
            self.ignore += 1

    def handle_endtag(self, tag):
        if tag in ("head", "script", "style", "template", "noscript", "svg"):
            self.ignore = max(0, self.ignore - 1)

    def handle_data(self, text):
        if not self.ignore and text.strip():
            self.parts.append(" ".join(text.lower().split()))


def html_signs(raw):
    flags = set()
    parser = Structure()
    parser.feed(raw)
    parts = parser.parts
    if not parts or any("fictício" in p for p in parts):
        return set()
    if len(" ".join(parts).split()) > 230:
        flags.add("density")
    long = [p for p in parts if len(p) >= 40]
    if len(long) > len(set(long)):
        flags.add("duplicate")
    if any(len(p.split()) > 45 for p in parts[:2]):
        flags.add("decision")
    return flags


def item_signs(item):
    flags = set()
    metrics = item["metrics"]
    if not metrics:
        flags.add("proof")
    if any(m["saved"] < 0 for m in metrics) and any(m["saved"] > 0 for m in metrics):
        flags.add("tradeoff")
    if len(item["reason"].split()) > 25:
        flags.add("decision")
    if len(metrics) > 3:
        flags.add("density")
    if len({json.dumps(m, sort_keys=True) for m in metrics}) != len(metrics):
        flags.add("duplicate")
    return flags


def summary_signs(data):
    flags = set()
    if data.get("synthetic", False) is not False:
        return set()
    items = data["items"]
    if len(items) > 5:
        flags.add("density")
    for item in items:
        flags.update(item_signs(item))
    return flags


def signs(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
        raise ValueError("use a small regular report")
    raw = path.read_text()
    if path.suffix == ".html":
        return html_signs(raw)
    if path.name.endswith(".summary.json"):
        return summary_signs(json.loads(raw))
    raise ValueError("expected .summary.json or static .html")


def save(path, content):
    file = tempfile.NamedTemporaryFile(mode="w", dir=ROOT, delete=False)
    try:
        with file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(file.name, path)
    finally:
        Path(file.name).unlink(missing_ok=True)


def candidate(rule):
    facts = EXAMPLES[rule]
    before = facts[2:] + facts[:2]
    after = list(dict.fromkeys(facts))
    visible = 4 if rule == "tradeoff" else 3
    if set(before) != set(after) or before.index(facts[0]) <= after.index(facts[0]):
        raise ValueError("candidate lost a fact or failed to advance the decision")
    def lines(rows):
        return "".join("<p>" + escape(x) + "</p>" for x in rows)
    return f"""<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Legibilidade</title>
<style>body{{font:15px/1.45 var(--font-sans,system-ui);margin:0;color:var(--foreground,CanvasText)}}
section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,250px),1fr));gap:14px}}
article{{border:1px solid var(--border,#8887);padding:16px;border-radius:var(--radius,12px)}}
h2,small{{font-size:13px;color:var(--muted-foreground,inherit)}}h1{{font-size:19px}}p{{margin:8px 0}}
summary{{cursor:pointer}}article:last-child p:first-of-type{{font-weight:650}}</style>
<small>Ensaio fictício · sem alteração no formato ativo</small><h1>{escape(RULES[rule])}</h1>
<section><article><h2>Referência</h2>{lines(before)}</article><article><h2>Proposta</h2>{lines(after[:visible])}
<details><summary>Detalhes</summary>{lines(after[visible:])}</details></article></section>
<p>Decisão da linha {before.index(facts[0])+1} para a primeira. Os {len(after)} fatos distintos continuam disponíveis.</p>
<small>A ordem é mensurável. Só o uso real confirma se ficou mais fácil de entender.</small></html>"""


def emit_candidate(data, day):
    rule = next((k for k in RULES if k in data["pending"]), None)
    if rule:
        save(ROOT / (rule + ".html"), candidate(rule))
        data["pending"].remove(rule)
        data["tested"].append(rule)
    data["days"][day] = rule
    return rule


def tick(now, report=None, feedback=None):
    state = json.loads((HOME / "state.json").read_text())
    if not state["start"] <= now < state["end"]:
        return
    ROOT.mkdir(mode=0o700, exist_ok=True)
    if ROOT.is_symlink() or ROOT.stat().st_uid != os.getuid():
        raise ValueError("unsafe report directory")
    with (ROOT / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = ROOT / "status.json"
        data = json.loads(path.read_text()) if path.exists() else {"pending": [], "tested": [], "days": {}}
        rule = None
        if report or feedback:
            signals = signs(report) if report else {feedback}
            if not signals:
                return
            data["pending"] = sorted((set(data["pending"]) | signals) - set(data["tested"]))
        else:
            day = datetime.fromtimestamp(now, ZONE).date().isoformat()
            if day in data["days"]:
                return
            rule = emit_candidate(data, day)
        save(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        if rule:
            print(RULES[rule])


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--observe", type=Path)
    group.add_argument("--feedback", choices=RULES)
    args = cli.parse_args()
    if (HOME / "state.json").is_file():
        tick(time.time(), args.observe, args.feedback)
