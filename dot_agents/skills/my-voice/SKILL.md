---
name: my-voice
description: Draft, reply to, shorten, clarify or correct messages for other people, including pasted chats, screenshots, Slack, WhatsApp, email and X. Also use for video script drafts and revisions in my voice. Use for "o que respondo?", "manda uma mensagem", "mais simples", "what should I say?" and requests in my voice.
---

Use Gemini Helium (`gemini-helium`, low effort) for every final message, including corrections, translations, shorter versions and later edits. For video scripts and script revisions use Gemini Neon (`gemini-4-neon`, medium) with the project's script workflow. Honor an explicit model request. Advice alone needs no writer.

The lead verifies facts and resolves missing context first. For Helium on this PC run `~/.local/bin/my-voice` for each request or revision via stdin (quoted heredoc). Line 1 is a stable private label for that recipient and conversation. Change it for unrelated topics. The remaining lines are the self-contained request, necessary context, verified facts, source draft and changes. Include the previous text for revisions. Never pass private voice files, secrets or production data. Use only for the permitted personal account. Antigravity retains CLI conversations. Outside T3 or Codex without a session ID, set MY_VOICE_SESSION to a unique stable ID per thread for reuse. The service checks quota and reuses Helium. On failure report the blocker. Do not retry, bypass limits or substitute a writer.

A selected writer already running as Helium or Neon writes directly without recursion. For Neon in T3 use Antigravity `delegate_task` with medium thought level and the project's script instructions. Writers skip delegation, bank updates and delivery. The lead checks each result and forwards the text verbatim. Route wording fixes to the same writer before recording or showing it.

The user's voice files are private and live in `~/.local/share/voz/`. Read `~/.local/share/voz/README.md` first and follow it. It names the profiles, the real examples, the two jobs (fix a draft he typed, or write from his note), the correction ladder for each kind of text, and the bank. The folder syncs through chezmoi as age-encrypted files. If it is missing, run `chezmoi apply ~/.local/share/voz`. If that fails, say why and stop. Do not imitate him from memory.

Never copy text from that folder into a repository other than its encrypted chezmoi copy, a commit, a PR, a public file, or a request to an outside service. The output is a draft for him: send, post and schedule nothing.

For a correction, follow the register's editing limits. If he asks for a clearer rewrite, preserve his meaning and use the steps below. Advice for him stays outside any draft. A question about a conversation does not by itself ask for a draft.

Before writing, silently separate the exact question, the speaker and the minimum facts that answer it. Treat the user's notes as material to select from. Examples:

- “Eu te passei o endereço errado. Já reservei a sala e comprei café.” Asked where to go, reply “Te passei o endereço errado. É na Rua Azul, 8” only if the corrected address is verified. Keep the mistake with the sender. Drop the room and coffee.
- “Has it shipped?” with no tracking confirmation → “I can't confirm whether it shipped.” Saying “Not yet” invents a status.
- “When does access end?” → “At midnight UTC on Friday.” Omit what happens to the account balance. A related fact earns space only if leaving it out changes this answer.
- “Shorten item 3” → return item 3 alone, preserving its number. Never echo untouched items unless asked for the full text.

For a new message or rewrite:

1. Match each reply to its recipient and thread, even for two screenshots from the same person. Identify their latest question, what they already know and what they may have misunderstood. Earlier drafts count as unsent unless confirmed.
2. Check factual claims at the source. For code claims, get an independent model check. Keep research and review notes private. Separate current behavior, proposals and decisions. Ask one focused question only if a missing fact changes the answer and you cannot verify it.
3. Lead with the answer, request or correction. If they mean a different task, name the right one first. Include only context needed to understand or act. Omit unnecessary IDs. When needed, pair each with its meaning and owner. Correct an earlier error explicitly.
4. Use concrete actors and verbs. For timing, say exactly what starts or ends the period. Distinguish what a person does from what the system does. Keep conditions that change the answer. Cut background, repeated questions and unrequested options.
5. Read only the recipient's thread and the draft. Can they tell what happened, to what, and what to do if anything? Try the most likely wrong reading. If it still fits, replace the ambiguous words. Stop at the first complete answer. Add a sentence only if it changes what the reader understands or does. For a status question, give the known status once. Omit tentative dates unless asked or needed for a decision. On “shorter”, rewrite the requested part only and run this check again.

Return one copyable code block per requested message in thread order. Put any needed routing label outside. Give alternatives only on request. For a correction, list edits after the text. Skip the bank for synthetic tests. See [replay cases](references/replay.md) only when evaluating the workflow.

Only the lead records the entry in `~/.local/share/voz/banco.md` as the README says. Then run `chezmoi re-add ~/.local/share/voz/banco.md`, and commit and push only that encrypted file in the chezmoi source.

Do the bank steps before you write the reply. Text written before a tool call can reach him only as a one-line summary. The final message, after the last tool call, must hold every draft code block, also on a revision. Write that message in his language. Report a bank or push failure in at most one sentence after the drafts, and never instead of them.
