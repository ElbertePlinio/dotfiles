"""Write a local PR impact page and its normalized measurements. See references/impact.md."""

import argparse
import hashlib
import json
import math
import re
from pathlib import Path

PR = re.compile(r"https://github\.com/[A-Za-z0-9-]+/(?!\.{1,2}/)[A-Za-z0-9_.-]+/pull/[1-9][0-9]*")


def fields(obj, keys, where):
    result = {}
    for key in keys.split():
        value = obj.get(key) if isinstance(obj, dict) else None
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{where}.{key} must be nonempty text")
        result[key] = value.strip()
    return result


def metric(raw, path):
    m = fields(raw, "label unit proof", path)
    if m["unit"] not in ("ms", "bytes"):
        raise ValueError(f"{path}.unit must be ms or bytes")
    for key in ("before", "after", "n"):
        x = raw.get(key)
        if type(x) not in (float, int) or not 0 <= x <= 2**53 - 1:
            raise ValueError(f"{path}.{key} must be a finite nonnegative number in the JS safe range")
        if key == "n" and (type(x) is not int or x == 0):
            raise ValueError(f"{path}.n must be a positive integer")
        m[key] = x
    before, after = m["before"], m["after"]
    m["saved"] = before - after
    m["percent"] = m["saved"] / before * 100 if before else None
    m["speedup"] = before / after if after and m["unit"] == "ms" else None
    if any(x is not None and not math.isfinite(x) for x in (m["percent"], m["speedup"])):
        raise ValueError(f"{path} has an out-of-range ratio")
    return m


def validate_item(raw, item, path):
    if item["risk"] not in ("baixo", "médio", "alto"):
        raise ValueError(f"{path}.risk must be baixo, médio or alto")
    if item["decision"] not in ("integrar", "aguardar", "descartar"):
        raise ValueError(f"{path}.decision must be integrar, aguardar or descartar")
    if "url" in raw:
        if not isinstance(raw["url"], str) or not PR.fullmatch(raw["url"]):
            raise ValueError(f"{path}.url must be an HTTPS GitHub PR link")
        item["url"] = raw["url"]
    if not isinstance(raw.get("metrics"), list):
        raise ValueError(f"{path}.metrics must be an array")
    item["metrics"] = [metric(m, f"{path}.metrics[{j}]") for j, m in enumerate(raw["metrics"])]
    return item


def normalize(data):
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("items must be an array")
    result = {"items": []}
    if "synthetic" in data:
        if type(data["synthetic"]) is not bool:
            raise ValueError("synthetic must be boolean")
        result["synthetic"] = data["synthetic"]
    seen = set()
    for i, raw in enumerate(data["items"]):
        path = f"items[{i}]"
        item = fields(raw, "id title risk decision reason base head", path)
        if item["id"] in seen:
            raise ValueError(f"{path}.id must be unique")
        seen.add(item["id"])
        result["items"].append(validate_item(raw, item, path))
    return result


PAGE = r"""<!doctype html>
<html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Impacto das alterações</title>
<style>
:root{color-scheme:light dark;--line:#d4d4d8;--sub:#52525b;--good:#047857;--bad:#b91c1c;--paper:#fff}
@media(prefers-color-scheme:dark){:root{--line:#404047;--sub:#b4b4bd;--good:#34d399;--bad:#ff8087;--paper:#171717}}
body{margin:0;background:transparent;font:14px/1.45 var(--font-sans,system-ui,sans-serif);color:var(--foreground,CanvasText);
font-variant-numeric:tabular-nums;overflow-wrap:anywhere;--edge:var(--border,var(--line));--dim:var(--muted-foreground,var(--sub))}
form,.line{display:flex;align-items:baseline;flex-wrap:wrap;gap:6px 14px;justify-content:space-between}
label{flex:1 1 120px;font-size:13px;color:var(--dim)}label:first-child{flex-grow:2;flex-basis:190px}
select{display:block;margin-top:4px;padding:7px;width:100%;font:inherit;color:var(--foreground,CanvasText);
background:var(--card,var(--paper));border:1px solid var(--edge);border-radius:var(--radius,8px)}
p{margin:8px 0}#demo{font-weight:650}#count,small,.proof{color:var(--dim);font-size:13px}
details{border-top:1px solid var(--edge);padding:12px 0}
summary{cursor:pointer}summary::marker{color:var(--dim)}strong{font-size:15px}small{display:block;margin-top:3px}
.measure{margin-top:10px}.line span{flex:1 1 180px}.line b{white-space:nowrap}
.gain{color:var(--success-foreground,var(--good))}.loss{color:var(--destructive-foreground,var(--bad))}
.track{display:block;height:5px;background:var(--edge);border-radius:4px;margin-top:6px}
.track i{display:block;height:100%;border-radius:inherit;background:currentColor}
.proof{border-left:2px solid var(--edge);padding-left:12px}a{color:inherit}
:focus-visible{outline:2px solid currentColor;outline-offset:2px}
@media(max-width:410px){label:first-child{flex-basis:100%}.line{gap:2px}.line span{flex-basis:100%}}
</style>
<main aria-label="Impacto das alterações">
<p id="demo" hidden>Exemplo fictício · dados simulados</p>
<form>
<label>Ordenar por<select id="sort"><option value="ms">Tempo poupado por execução</option>
<option value="speedup">Aceleração</option><option value="bytes">Espaço poupado</option></select></label>
<label>Recomendação<select id="decision"><option value="">Todas</option><option>integrar</option>
<option>aguardar</option><option>descartar</option></select></label>
<label>Risco<select id="risk"><option value="">Todos</option><option>baixo</option><option>médio</option><option>alto</option></select></label>
</form>
<p id="count" role="status"></p><section id="results" aria-label="Alterações"></section>
</main>
<script>
'use strict';
const data=__DATA__;
const byId=id=>document.getElementById(id);
const number=new Intl.NumberFormat('pt-BR',{maximumSignificantDigits:5});
const fmt=x=>number.format(x);
const amount=(x,u)=>fmt(x)+' '+(u==='ms'?'ms':'B');
const choices={integrar:'Integrar',aguardar:'Aguardar',descartar:'Descartar'};
function add(parent, tag, text='', cls=''){
  const el=document.createElement(tag);
  el.className=cls;
  el.textContent=text;
  parent.append(el);
  return el;
}
const expanded=new Set();
function render(){
  const mode=byId('sort').value;
  const value=m=>mode==='speedup'?m.speedup:m.unit===mode?m.saved:null;
  const rows=data.items.filter(item=>['risk','decision'].every(k=>!byId(k).value||item[k]===byId(k).value));
  const scores=new Map();
  let max=0;
  for(const item of rows){
    let best=-Infinity;
    for(const m of item.metrics){
      const x=value(m);
      if(x!==null){best=Math.max(best,x);max=Math.max(max,Math.abs(x))}
    }
    scores.set(item,best);
  }
  rows.sort((a,b)=>scores.get(b)-scores.get(a));
  const root=byId('results');
  root.replaceChildren();
  byId('count').textContent=rows.length?rows.length+' de '+data.items.length+' · Maior valor por alteração, sem somar medições.':'Nenhuma alteração encontrada.';
  for(const item of rows){
    const card=add(root,'details');
    card.open=expanded.has(item.id);
    card.ontoggle=()=>card.open?expanded.add(item.id):expanded.delete(item.id);
    const top=add(card,'summary');
    add(top,'strong',item.id+' · '+item.title);
    add(top,'small',choices[item.decision]+' · risco '+item.risk);
    const explain=item.decision!=='integrar'||item.metrics.some(m=>m.saved<0);
    if(explain)add(top,'p',item.reason);
    if(!item.metrics.length)add(top,'small','Sem medição comparável');
    for(const m of item.metrics){
      const box=add(top,'div','','measure');
      const line=add(box,'div','','line');
      add(line,'span',m.label);
      const tone=m.saved>0?'gain':m.saved<0?'loss':'';
      const delta=m.saved===0?'Sem mudança':amount(Math.abs(m.saved),m.unit)+(m.saved>0?' a menos':' a mais');
      const speed=m.unit==='ms'&&m.speedup!==null&&m.speedup>1?' · '+fmt(m.speedup)+'×':'';
      add(line,'b',delta+speed,tone);
      add(box,'small',amount(m.before,m.unit)+' → '+amount(m.after,m.unit)+(m.percent===null||!m.saved?'':' · '+(m.saved<0?'+':'−')+fmt(Math.abs(m.percent))+'%'));
      const v=value(m);
      if(v!==null && max>0){
        const track=add(box,'span','','track '+tone);
        track.setAttribute('aria-hidden','true');
        add(track,'i').style.width=100*(Math.abs(v)/max)+'%';
      }
    }
    if(!explain)add(card,'p',item.reason);
    const proof=add(card,'div','','proof');
    add(proof,'p','Base '+item.base+' → revisão '+item.head);
    for(const m of item.metrics)add(proof,'p',m.label+' · n = '+m.n+' · '+m.proof);
    if(item.url){
      const link=add(proof,'a','Abrir '+item.id+' no GitHub');
      link.href=item.url;link.target='_blank';link.rel='noopener noreferrer';
    }
  }
}
byId('demo').hidden=!data.synthetic;
document.querySelector('form').onchange=render;
render();
</script></html>
"""



def metric_blocks(m):
    blocks = []
    if len(m["label"]) > 60:
        raise ValueError("use a short chart title (60 characters)")
    unit = "ms" if m["unit"] == "ms" else "B"
    blocks.append({"block": "chart", "kind": "bar", "unit": unit,
                   "title": m["label"], "labels": ["Antes", "Depois"],
                   "series": [{"label": unit, "values": [m["before"], m["after"]]}]})
    change = "a menos" if m["saved"] > 0 else "a mais"
    label = f'{abs(m["saved"]):.6g} {unit} {change}' if m["saved"] else "Sem mudança"
    if m["percent"] is not None and m["saved"]:
        label += f' ({abs(m["percent"]):.2f}%)'
    if m["speedup"] is not None and m["speedup"] > 1:
        label += f' · {m["speedup"]:.3g}×'
    blocks.append({"block": "text", "text": f'{label} · n = {m["n"]} por versão'})
    return blocks


def painel(data, item_id):
    """Build arguments for the native Hermes card tool. No transport or actions."""
    if data.get("synthetic"):
        raise ValueError("do not send demonstration data to Panteão")
    item = next((r for r in data["items"] if r["id"] == item_id), None)
    if not item:
        raise ValueError("unknown item")
    if len(item["metrics"]) > 6:
        raise ValueError("choose up to six representative measures for the native card")
    title = f'{item_id} · {item["title"]}'
    reason = f'Sugestão de {item["decision"]} · risco {item["risk"]}. {item["reason"]}'
    if len(title) > 140 or len(reason) > 240:
        raise ValueError("shorten the native card title (140) or recommendation (240)")
    key = json.dumps([item.get("url", item_id), item["head"]]).encode()
    revision = f'{item["base"]} → {item["head"]}'
    blocks = [{"block": "text", "text": revision, "style": "mono"}]
    if item.get("url"):
        blocks.append({"block": "text", "text": item["url"], "style": "caption"})
    if not item["metrics"]:
        blocks.append({"block": "text", "text": "Sem medição comparável."})
    for m in item["metrics"]:
        blocks.extend(metric_blocks(m))
    return {"template": "painel", "dedupe_key": "impact." + hashlib.sha256(key).hexdigest(),
            "data": {"title": title, "why": reason, "ui": {"v": 2, "state": {},
                     "root": {"block": "stack", "children": blocks}}}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--painel", metavar="ITEM_ID", help="emit one local pickdeck_card_create input only")
    args = parser.parse_args()
    source = args.input
    if source.suffix.lower() != ".json":
        parser.error("expected a .json file")
    try:
        data = normalize(json.loads(source.read_text(encoding="utf-8")))
        if args.painel is not None:
            print(json.dumps(painel(data, args.painel), ensure_ascii=False, allow_nan=False))
            return
        summary = json.dumps(data, indent=2, allow_nan=False)
        page = PAGE.replace("__DATA__", summary.replace("<", r"\u003c"))
        for suffix, content in ((".summary.json", summary + "\n"), (".html", page)):
            target = source.with_suffix(suffix)
            if target.is_symlink() or (target.exists() and target.stat().st_nlink > 1):
                raise ValueError(f"refusing linked output {target}")
            target.write_text(content, encoding="utf-8")
            print(target)
    except (ValueError, OSError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
