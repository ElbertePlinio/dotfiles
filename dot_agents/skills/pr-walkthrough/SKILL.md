---
name: pr-walkthrough
description: Use when the user wants to review a PR or branch together, understand how it works, or learn the codebase or language from it ("revisa comigo", "me ajuda a revisar esse PR", "walk me through this PR"). It builds a guided review page with real code, reviewer questions, and break-it experiments. For an independent reviewer pass, use the review skill instead.
---

Build a guided review that lets the user check the PR and learn from it. The result is one local page, plus a lab worktree where the user can break things. Never edit the PR branch in this skill. A change the user approves later is separate work.

1. Read the whole diff and the code around it. Read the repo's rules, such as AGENTS.md and ADRs, and find the one or two invariants the PR must never break. Order the tour as data flows through the code: interfaces and inputs, the core, the wiring, then the tests.
2. Create a detached lab worktree from the PR head, beside the user's other worktrees, named `review-<pr>-lab`. Run the tests there once with the race detector or the language's equivalent.
3. Probe each claim the PR makes. For each fix or guard, break it in the lab with a one-line mutation, run the focused test, save the real output, and revert. A mutation that every test survives is a real finding. Check per-function coverage for paths no test runs. Also check whether the live evidence proves the path, or only proves the end state.
4. For a gap worth a test, write a candidate test in the lab. Show that it passes on the PR head and fails under the mutation. Leave it in the lab. Never add it to the branch without the user's approval.
5. Write the page from [the template](references/template.html), in the user's language and in dark mode. Put first what waits on the user: the gaps, the design choices to own, the nits, and the next step, each with a recommendation. Then add the lab commands and 6 to 10 stops. Each stop holds what the code does, a short excerpt copied from the file with `path:line`, the language concepts that the excerpt uses, reviewer questions with your answer folded, and an experiment with its command and real output. End with the tests, what each piece of evidence proves, a glossary, and next steps for learning.
6. Check the page with `html_preview` and fix any console error. Then show it with `html_render`, and link the file. Outside T3 Code, give the path.
7. Reply in a few sentences: the main findings, what you recommend, the lab path, and the command that removes the lab.

Every claim on the page must come from code you read or a command you ran. Verify line numbers, call order, and the reasons for each fix before you write them. Never invent test output. Explain a language concept only where the excerpt uses it. Keep secrets, credentials, and private data out of excerpts and outputs.

The walkthrough is done when the page renders with no console errors. Every experiment must show output from a real run, and every finding must have a recommendation. The PR branch must be unchanged, and the user must have the lab path and its removal command.
