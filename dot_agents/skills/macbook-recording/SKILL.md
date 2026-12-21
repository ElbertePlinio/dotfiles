---
name: macbook-recording
description: Use for gameplay recording, HDMI audio routing or sharing the UGREEN capture card through OBS on the MacBook. Also use to check, stop or retrieve those clips. Includes "record my game", "grava a partida", "grava pelo Mac" and "para a gravação" in that context. Skip local screen recordings, meeting recordings and product demos unless the user specifies this setup.
disable-model-invocation: true
---

For gameplay, use the MacBook unless the user specifies another recorder. If "record this" could refer to different sources, clarify the source first. Questions, setup and status checks never authorize a recording.

The managed Mac encodes the full HDMI feed. Its administrators may see the source. Check the PC display for private windows and notifications first. The receiver encrypts OBS output on the Mac with age before SSH transfers it to the encrypted 4 TB SSD. Keep the private key on the PC. Never print, replace or send it. If encryption fails, stop. Never fall back to local Mac storage, a microphone, desktop capture or a live stream.

Never send Discord audio to HDMI, OBS, recordings or the shared stream. Keep calls and notifications on their existing private outputs. Only duplicate the requested game or desktop app's own playback stream for that session. Never use the system mix, an output monitor or HDMI as the default output. Preserve headphone playback.

Before routing, recording or sharing, check the default sink with `pactl get-default-sink`. Trace every incoming HDMI link to its source with `pw-dump`. Verify only the selected app feeds HDMI. Recheck after routing, app restarts or device changes. If isolation is uncertain, leave capture audio off and report it. Never change unrelated audio routes. For sharing, use only the OBS projector window and isolated game audio.

1. On the PC, run `python3 ~/.agents/skills/macbook-recording/scripts/check.py`. It checks the saved setup without starting capture. Confirm the live OBS profile `UGREEN PC SSD`, collection `UGREEN HDMI` and scene `HDMI`. Check the game and HDMI audio activity. A previous one-session audio route expires with the game. Get permission before changing audio routing outside the request.
2. For a new clip, check for an existing receiver or recording first. Start `systemd-run --user --collect --unit=ugreen-receiver "$HOME/.local/bin/ugreen-receive"` once. Run `id=$(systemctl --user show ugreen-receiver.service -p InvocationID --value)` and retain the ID. Check `journalctl --user _SYSTEMD_INVOCATION_ID="$id" --no-pager` for Ready. This means OBS has ten minutes to connect. Recording has not started.
3. Use an available, authorized OBS control to start recording on the Mac. If OBS is closed, the prepared profile can start with `open -a OBS --args --profile "UGREEN PC SSD" --collection "UGREEN HDMI" --scene HDMI --startrecording` on the Mac. Check that you can stop a timed clip before starting it. If OBS is open and remote control is unavailable, ask the user to click Start Recording. Do not enable remote control or restart an active session.
4. Confirm OBS reports Recording Start and a new `HDMI-*.partial.ts.age` grows in `~/Videos/OBS/UGREEN/`. For an open-ended request, leave the receiver running and report the confirmed state. To finish, stop recording in OBS first. If necessary, ask the user to click Stop Recording. Killing the receiver interrupts the file.
5. Match the Saved message to the final `.ts.age` file. Run `~/.local/bin/ugreen-receive --verify "$clip"` to authenticate it and check the tracks. Expect 1080p60 and stereo at 48 kHz. Compare the video packet count with the requested duration. Report the absolute path. Preserve partial files and exclude `Checks/` from retrieval.

Use UGREEN Player or `~/.local/bin/ugreen-receive --play "$clip"` on the PC. Only export an unencrypted copy on explicit request. Older MKV recordings remain unchanged.
