---
name: session-record
description: Use whenever the user asks to record their screen, desktop, or live usage session, or to stop or inspect an active session recording. Triggers include "grava eu usando", "grava aí", "grava a tela", "grava minha sessão", "pode gravar", "record my screen", "record me using this", "record this session", "para a gravação", "pode parar", "finalizei", and "stop recording" during local debugging or feedback. Skip gameplay recording on the MacBook (use macbook-recording) and marketing demo editing (use product-demo-video).
---

Start the recording on your very first tool call with `session-record start --label <short-slug>`. Do not probe recorders, help text, Wayland sockets, monitors, or PulseAudio devices first. The `session-record` CLI detects the Wayland display, starts GPU capture with merged microphone and desktop audio, detaches it in a user systemd unit, and returns JSON in under one second.

Use the defaults (`1080p`, `30` fps, `--audio both`, cursor visible) unless the user asks for other settings. Pass `--audio mic`, `--audio desktop`, or `--audio none` when requested, `--res native` or `--fps 60` for high detail, `--out <path>` for a specific path, `--note <text>` to store a starting marker, or `--replace` to replace a running recording.

Reply as soon as `session-record start` returns `"ok": true` so the user can begin right away. Include the output path and confirm that recording is active. Do not run extra log checks or workspace setup before that reply unless the user asked for them first.

When the user finishes and wants you to inspect what happened, run `session-record stop --review` in one command. It sends SIGINT to the exact recorded PID, waits for the MP4 to finalize, transcribes spoken notes and audio with timestamps, and extracts keyframes plus a timestamped contact sheet in parallel. If the user only wants to stop without analysis, run `session-record stop`.

Read the returned `transcript` and open `sheet_file` to find the exact seconds where each issue or spoken note happens. To inspect a specific moment closely, run `session-record inspect last --range START-END --fps 2` or `session-record inspect last --at T1,T2` and open only those frames.

Use `session-record status` to check active recordings and `session-record cancel` to stop and delete one. Never stop `gpu-screen-recorder` with `pkill -x`, because Linux truncates process names to 15 characters and leaves the recorder running. Complete the task only after `session-record` confirms `"ok": true` for the requested start, stop, or inspection.
