---
name: descomplica-100
description: Use when the user asks to finish, complete, or bring Descomplica course disciplines and lessons to 100% in the lab browser, including closing the microcertificate modal, dismissing "Resumo desbloqueado!", advancing videos and slides, and running the Auto Answer userscript on exercises. Trigger on mentions of Descomplica, aulas, faculdade, completing lessons, or leaving everything at 100%, even if the user does not say "skill".
disable-model-invocation: true
---

# Descomplica 100%

Goal: leave every discipline and every lesson at 100% on `aulas.descomplica.com.br`.

## Environment

Work in an isolated Brontes lab browser (`brontes-use --mode lab`), never the user's personal Helium browser. Use the dedicated persistent profile `estudos`; keep the college name out of profile and session names.

```bash
brontes-use --mode lab session create --type browser --profile estudos
brontes-use --mode lab session watch --control --id <id>
```

The session JSON gives the CDP port. Drive the page over CDP (`/json/list`, `Page.navigate`, `Runtime.evaluate`) or through the viewer. The profile keeps the login across sessions, so the user logs in once.

The profile must have Tampermonkey with `Allow User Scripts` on and the userscript `Descomplica - Auto Answer (GPT 6 Luna)` installed. The unpacked extension lives at `~/.pickforge/lab/extensions/tm`. If a fresh profile lacks it, load it with CDP `Extensions.loadUnpacked`, enable the toggle in `chrome://extensions/?id=<id>`, then install `~/Projects/Personal/scripts/descomplica-auto-answer.user.js`.

The userscript calls CLIProxyAPI at `http://127.0.0.1:8317/v1` and reads its client key from Tampermonkey storage as `codexApiKey`. Never read or type the user's credentials or the key. If the userscript prompts for the key, stop and hand over.

## Rules from the user

- Microcertificate modal ("Parabéns! Aqui está o seu microcertificado"): close with the X.
- "Resumo desbloqueado!": click "Conhecer o resumo" the first time. That dismisses it for good, so the pop-up stops appearing in later lessons. Close the summary view it opens and continue. If it still appears later, use "Ver mais tarde".
- Do not watch the lessons. Click each item in the right sidebar once, wait a few seconds until it registers as watched, then click the next item. That is enough; the platform marks it without the video reaching the end.
- Turn off "Quiz Inteligente" on the first video: pause it, uncheck the option at the bottom of the player, and continue. It should disable the in-video quizzes for every lesson; verify on the next video and repeat if it comes back.
- In-video quiz modal (a question with alternatives, "Ver novamente o trecho desse tópico", and "Pular quiz"): close with the X or click "Pular quiz". These quizzes "não valem pontos" and only reinforce the content, so never answer them; skip and continue.
- The userscript (v3.1 and later) re-adds the Auto Answer and Copy Questions buttons by itself, usually within 2 seconds of an SPA change or DOM redraw. If they are missing, wait a couple of seconds first. Reload (F5) only if they are still missing, and never treat the exercise as unanswerable.
- Enter every discipline below 100% and leave it at 100%.
- Completion is what the platform shows: a lesson row is complete when it has a full green bar and a check, and a discipline is complete when its bar is full with a check. Verify visually. Do not redo lessons that already show complete, and do not trust a DOM or text scan that says "partly done" when the visual bar is full.
- Review lists ("Lista de Revisão I/II", N questões) sit as separate cards in the discipline carousel. Complete them with Auto Answer too.
- Do every graded exercise, including the "pensar e responder" ones.
- Finish with every discipline and every lesson at 100%.

## Procedure

1. Open `https://aulas.descomplica.com.br/graduacao/<course>/disciplinas` and read each discipline's percentage.
2. Open each discipline below 100%. Its lesson rows show percentages; work through the rows that are not 100%.
3. Open a lesson. Content sits in the right sidebar as videos, readings, and exercises. Consume every item, not only the first.
4. Video and reading items: do not watch or read them. Click each item in the right sidebar once, wait a few seconds until it registers as watched, then click the next item. The platform marks it consumed without the video reaching the end.
5. Turn off Smart Quiz on the first video: pause it, uncheck "Quiz Inteligente" at the bottom of the player, and continue. It should disable the in-video quizzes for all lessons. If a quiz still appears, dismiss it with the X or "Pular quiz".
6. Exercise: the userscript adds `Auto Answer (GPT 6 Luna)` and `Copy Questions` at the bottom right. If the buttons are missing, wait a couple of seconds for the userscript to re-add them; reload (F5) only if they stay missing. Then click Auto Answer or press `Ctrl+Shift+A`. Wait for the status bar to report `Done! Correct: ... | Total: ...`, then click `Confirmar resposta` if it is still enabled. Confirm the per-question dots turn green.
7. When "Resumo desbloqueado!" appears, click "Conhecer o resumo" once so the pop-up never returns; close the summary view if it opens one. At the end of a lesson, click "Ir para próxima aula".
8. Verify visually: the discipline needs a full green bar and a check, and every lesson row must show a full green bar and a check. Do not run extra passes over lessons already marked complete. Repeat until every discipline is 100%.
9. Do the review lists ("Lista de Revisão I/II") too, as separate cards in the discipline carousel.

## Notes

- The page is a single-page app. Wait for content after each navigation and prefer visible text over brittle selectors.
- The userscript handles multiple choice only. For free-text or reflection exercises, answer directly in Portuguese and confirm. Do not skip them.
- If the userscript reports an API error, confirm CLIProxyAPI is running and that the model and key are configured. Do not retry in a loop.
- Keep the lab visible in the PiP and hand over for login, 2FA, CAPTCHA, or any password or API-key prompt.
