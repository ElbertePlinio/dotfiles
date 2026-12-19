Compare PRs and individual changes before review. Write the measurements to a local JSON file outside the repo. Run `python3 -I ~/.agents/skills/kickoff/scripts/impact.py input.json`. When showing the interactive comparison in T3, pass `input.html` to `html_preview`, then `html_render` with the measured height. When unavailable, link the local HTML file. The same run writes `input.summary.json` for local consumers. Keep all three files private.

Use a unique `id` per change. Include the repository in the ID across projects. Give the two tested revisions in `base` and `head`. An optional `url` must point to a GitHub PR over HTTPS. Choose `baixo`, `médio` or `alto` for risk. Explain the recommendation `integrar`, `aguardar` or `descartar` in `reason`. Include frequency of use, overlap or uncertainty when known. The report never decides or merges.

Use one metric per operation and unit. Compare the same workload, machine and statistic on both revisions. Record the statistic in `label`, sample count per revision in `n` and a local evidence reference in `proof`. Use nonnegative milliseconds or bytes. When evidence is missing, send `"metrics": []` and explain the gap. Never invent a baseline or substitute zero. Leave out credentials, raw logs and private production data.

The summary preserves these fields and adds `saved` (before minus after), `percent` (100 × saved / before) and `speedup` (before / after for milliseconds). A zero denominator or inapplicable ratio gives null. Negative savings mean regression. Each sort ranks the largest individual value per change, with missing values last. Bars compare magnitudes for the selected measure. No totals or daily savings are inferred.

Synthetic example. Keep `synthetic` true for demonstrations. Omit it for measured results.

```json
{
  "synthetic": true,
  "items": [{
    "id": "PR 12",
    "title": "Abrir pastas grandes",
    "base": "base-demo",
    "head": "head-demo",
    "risk": "baixo",
    "decision": "integrar",
    "reason": "A mesma pasta abriu mais rápido nas duas séries.",
    "metrics": [{
      "label": "Abrir pasta de 1.000 arquivos, mediana",
      "unit": "ms", "before": 240, "after": 90,
      "n": 30, "proof": "Ensaio fictício A"
    }]
  }]
}
```

In T3 use the native response for ordinary work. Use the interactive comparison for a choice among changes or when requested. For a single change give the baseline, result, evidence and recommendation inline. A functional fix can have a reproducible behavioral result with no timing claim. Include regressions even when the primary measure improves. Compare elapsed critical paths, never the sum of concurrent durations. Include total usage and retry overhead when measured. Never turn subscription pressure into money.

In Hermes use the native Panteão painel. With a sanitized local input run python3 -I ~/.agents/skills/kickoff/scripts/impact.py input.json --painel "ITEM_ID" once for the item. This emits only pickdeck_card_create arguments. It rejects demonstrations. Use up to six comparable measures, including any regression. Retain the full evidence locally. Include the project and change in a stable ID. The key covers PR or item and head. Keep each new revision distinct.

Check pickdeck_templates and the native channel permissions before delivery. For a permitted report use the entire emitted object as the top-level arguments to pickdeck_card_create. Pass template, dedupe_key and data separately. Keep the card_id and check deduped. For a changed recommendation use pickdeck_card_update with the existing card_id and only the inner data object. Do not resend unchanged results. Never interpret a report as an approval. A pending native T3 decision stays the only question. If the card tool or shared artifact is unavailable, keep the local comparison, state that delivery was not confirmed and never bypass the plugin. No direct database, external upload or new relay.


Lead with the decision and the reason for waiting. Keep a loss next to its gain. Use the shortest wording that preserves risk, missing evidence, units, sources and the next action. Keep secondary detail one step away. For Hermes honor the owner's existing layout and the native card skill.

During the local trial, after a real personal comparison on the owner's PC, run python3 -I ~/.hermes-next/scripts/impact_readability.py --observe input.summary.json if installed. For a new local static HTML report under the same permission, use that single file instead. Never scan directories, open remote content or inspect unrelated reports. Skip synthetic, team, private customer and production data. This records only categories of presentation issues. For explicit owner feedback use --feedback decision, proof, density, duplicate or tradeoff. Never treat silence or dismissal as approval.

The nightly Hermes job checks the local categories once and produces at most one illustrative alternative per day. It never edits templates or sends messages. Review ~/.local/state/kickoff-pilot/legibilidade/status.json at pilot close. Do not repeat a tested idea. Compare a candidate with unseen examples on a phone and desktop. Reject any loss of evidence, risk, a required action or an owner's preference. Ask for a choice only if a real trade-off remains. Do not apply an experiment automatically.
