---
name: design-principles
description: Use to write, review or apply the durable principles a project decides by, covering product, architecture and design system. Triggers include "princípios do projeto", "design principles", starting a new app, keeping apps consistent with each other, and an open decision in a repo that has docs/principles.md.
metadata:
  origin: Idea from a post by @poteto on X (2026-12-28), written from scratch for this setup.
---

A principle settles a choice between two good options without asking the owner. If nobody would argue the other side, it is not a principle.

## Layers

Read from the top. A lower layer adds to the one above and never contradicts it.

1. Owner and workspace: `CORE_PROFILE.md` in AgentMemory and the workspace `STANDARDS.md`.
2. Shared design system, when the workspace has one. It owns typography, color, components, icons and motion. For Pickforge, start at the catalogue named in the workspace `AGENTS.md`.
3. Project: `docs/principles.md` in the repo. Hold only what is specific to this product. Link to the layers above and to the repo's `AGENTS.md` instead of copying them. In a public repo, never link or quote AgentMemory, workspace files outside the repo or private projects.

A personal app outside a shared system keeps its own identity. Its design document takes the place of layer 2.

## Apply

Name the principle that decides and act on it. When two conflict, the higher layer wins. Within a layer, the order in the file decides. When none applies, choose, record the choice where the task already reports decisions, and propose a principle only if the same choice is likely to return.

New ideas are welcome inside the structure. If the shared system lacks what a screen needs, never add a local color, size, curve or component to fill the gap. Test the idea with [empirical-research](../empirical-research/SKILL.md). If it wins, add it to the shared package and catalogue, then use it from there. If it loses, use what the system has. Keep exceptions for values the product does not choose, such as another company's logo colors, and record each with a reason in the shared checker's file.

## Write

Draft from evidence: the spec, rejected proposals, review lessons, closed issues and corrections the owner made. Do not invent values the project has never shown. Keep at most seven, most important first:

```markdown
## 1. <Rule in one sentence>

Choose <A> over <B>. <Why, in one or two sentences.>
Evidence: <issue, PR or spec section>
Enforced by: <check or command, or "review">
```

Turn a rule into a check when one can catch it, and reuse the shared checker before writing another. Show the owner the draft with the doubtful ones marked. A principle takes effect once the owner accepts it. Change one only with new evidence and the owner's approval.

A draft ends with the list and the doubtful ones marked for the owner. The principles are done when each one has evidence, none repeats a higher layer, the owner has accepted them, and the repo's `AGENTS.md` points to the file in one line.
