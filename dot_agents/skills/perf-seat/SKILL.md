---
name: perf-seat
description: Use for performance work in any project, such as speed, optimization, caching, load time, memory, or a slow command, build, page, or query.
---
Gemini 4 Neon owns performance work. If Neon already measures and implements the change, skip a duplicate advisory run. Otherwise use one independent assessment. Reuse measurements for an unchanged revision.

Route. In T3 Code, start it with `delegate_task`: provider `antigravity`, model `gemini-4-neon`, `thought_level` `high` in `target.options`, role `research`, mode `async`. Start it as soon as the slow path is named, and keep your own work going. Outside T3 Code, run it through the Antigravity CLI from the repo root: `agy --model gemini-4-neon --effort high --mode plan -p="<brief>"`.

Brief. Give the slow command or path, how to run it, the current measured time, and what must not change. Ask for the cause with evidence, ideas ranked by measured gain, an exact patch, and the risks. In read-only mode, the lead runs any experiments that need writes. It never edits the repo.

Use. The current author keeps the code. Verify each claim with your own measurement on the same input before you use it, and check that the output does not change. Report which ideas came from Neon and what your measurement showed. When Antigravity reports a usage limit or cannot run, skip the read and say so. Never substitute another model without saying so.
