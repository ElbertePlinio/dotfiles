"""One quiet, read-only Panteão view. Never delay a handoff on a card."""
from datetime import datetime
import fcntl
import json
import logging
import os
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import merge_window as q

INTENT = "merge_windows"
PHASES = dict(active="Preparando", validating="Em validação", running="Testando",
              validated="Testado", ci="CI", ready="Para merge")


def stamp(value, pattern="%H:%M"):
    return datetime.fromtimestamp(value).astimezone().strftime(pattern)


def line(row, position, now):
    repo = row["repo"].split("/")[1]
    owner = row["owner"]
    owner = owner if len(owner) <= 64 else owner[:24] + "…" + owner[-36:]
    name = f'{repo} → {row["base"]} · {row["item"]}'
    if row["start"]:
        return f'{name}\n{PHASES[row["phase"]]} até {stamp(row["until"])} · {owner}'
    return f'{name}\n{position}º na fila · {(now-row["joined"])//60} min de espera · {owner}'


def turns(queue, now):
    rows = []
    positions = {}
    for r in sorted(queue, key=q.target)[:10]:
        key = q.target(r)
        positions[key] = positions.get(key, 0) + int(not r["start"])
        rows.append(line(r, positions[key], now))
    if len(queue) > 10:
        rows.append(f"Mais {len(queue)-10} na consulta local.")
    return rows


def view(queue, history, now):
    rows = turns(queue, now)
    started = [r for r in history + queue if r["start"]]
    waits = sum(r["start"]-r["joined"] for r in started)
    advances = sum(r["advance"] for r in started)
    merged = sum(r["outcome"] == "merged" for r in history)
    expired = sum(r["outcome"] in ("expired", "abandoned") for r in history)
    rows.append(f"Últimos 7 dias · {merged} merges confirmados · {expired} abandonos ou prazos vencidos")
    rows.append(f"Espera até assumir a vez · {waits} s no total")
    if advances:
        rows.append(f"Próximas validações começaram {advances} s antes dos prazos, no total. Economia de CPU não medida.")
    live = sum(bool(r["start"]) for r in queue)
    why = f'{live} em andamento · {len(queue)-live} na fila' if queue else "Fila livre"
    return why, rows


def data(why, rows, now):
    blocks = [dict(block="text", text=text) for text in rows]
    blocks.append(dict(block="text", style="caption", text="Fila local · " + stamp(now, "%d/%m %H:%M %Z")))
    return dict(title="Fila de merges", why=why,
                ui=dict(v=2, state={}, root=dict(block="stack", children=blocks)))


def plugin():
    root = Path.home() / ".hermes-next"
    os.environ["HERMES_HOME"] = str(root)
    sys._hermes_pin_default_home = True
    sys.path[:0] = [str(root / "hermes-agent"), str(root / "plugins")]
    logging.disable(logging.CRITICAL)
    import hermes_bootstrap, pickdeck
    pickdeck._load_pd()
    from pickdeck_pd import tools, hermes_seam
    q.require(hermes_seam.root_home() == root and hermes_seam.plugin_enabled(), "check the owner plugin")
    return tools


def deliver(tools, memo, payload):
    ctx = SimpleNamespace(profile_name="default")
    if not memo.get("card"):
        plan = tools.make_templates(ctx)({"intent": INTENT})
        q.require(plan.get("ok"), "template unavailable")
        made = tools.make_card_create(ctx)(dict(template="painel", intent=INTENT,
            dedupe_key=INTENT + "." + memo["day"], data=payload))
        q.require(made.get("ok"), "card refused")
        memo["card"] = made["card_id"]
        if not made["deduped"]:
            return
    result = tools.make_card_update(ctx)(dict(card_id=memo["card"], data=payload))
    error = result.get("error", {})
    if error.get("code") == "C_VALUE" and error.get("path") == "card_id":
        memo["closed"] = True
        return
    q.require(result.get("ok"), "update refused")


def receipt(path, queue, history, now):
    memo = json.loads(path.read_text()) if path.exists() else {}
    day = stamp(now, "%Y%m%d")
    recent = history and stamp(history[-1]["end"], "%Y%m%d") == day
    if not queue and not memo.get("busy") and not recent:
        return None
    if memo.get("day") != day:
        if not memo.get("card") or memo.get("closed"):
            memo = dict(day=day)
        else:
            memo.update(day=day, failures=0, retry=0)
    return memo


def refresh(queue, history, now):
    path = q.ROOT / "panel.json"
    memo = receipt(path, queue, history, now)
    if memo is None:
        return "idle"
    if memo.get("closed") or memo.get("failures", 0) >= 2 or now < memo.get("retry", 0):
        return "paused"
    why, rows = view(queue, history, now)
    digest = q.fingerprint(why, rows)
    if digest == memo.get("sent"):
        return "unchanged"
    memo.update(failures=memo.get("failures", 0)+1, busy=True, retry=now+5*q.MINUTE)
    q.write_json(path, memo)
    deliver(plugin(), memo, data(why, rows, now))
    memo.update(sent=digest, failures=0, retry=0, busy=bool(queue))
    q.write_json(path, memo)
    return "closed" if memo.get("closed") else "updated"


def main():
    os.umask(0o077)
    with (q.ROOT / "panel.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with q.transaction() as (state, now):
            queue = q.snapshot(state)
        return refresh(queue, state["history"], now)


if __name__ == "__main__":
    try:
        print(main())
    except Exception:
        sys.exit("Merge panel unavailable. Check the owner plugin and local queue.")
