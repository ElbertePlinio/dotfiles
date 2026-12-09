---
name: my-voice
description: Use when the user asks to write or fix a message, email, Slack message, WhatsApp message or X post as himself, in his own voice or tone ("no meu tom", "do meu jeito", "como eu escrevo").
---

The user's voice files are private and live in `~/.local/share/voz/`. Read `~/.local/share/voz/README.md` first and follow it. It names the profiles, the real examples, the two jobs (fix a draft he typed, or write from his note), the correction ladder for each kind of text, and the bank. The folder syncs through chezmoi as age-encrypted files. If it is missing, run `chezmoi apply ~/.local/share/voz`. If that fails, say why and stop. Do not imitate him from memory.

Never copy text from that folder into a repository other than its encrypted chezmoi copy, a commit, a PR, a public file, or a request to an outside service. The output is a draft for him: send, post and schedule nothing.

The job is complete when he has the text in a code block ready to copy, each edit is listed when the job was a fix, and the entry is in `~/.local/share/voz/banco.md` as the README says. Then run `chezmoi re-add ~/.local/share/voz/banco.md`, and commit and push only that encrypted file in the chezmoi source.
