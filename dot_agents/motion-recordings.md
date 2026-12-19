Use a clip to answer a specific question about timing, order or continuity. Choose a relevant moment from a supplied reference. Keep the app's own design.

Use local clips with safe content. Keep recordings and outputs outside the repository. Isolate downloaded clips in a fresh directory. The helper uses Python 3, ffmpeg and ffprobe. Use a fresh output directory per run. For a new recording, aim for 30 fps or more and include a pause before and after the action.

```sh
motion-frames windows "$clip" --out "$out/full"
```

If FFmpeg lacks drawtext, read the matching .times.json next to each sheet. Each row lists nominal offsets in milliseconds from left to right. Pairs show the reference on the left. Disregard blank tiles at the end.

Inspect overview.png for context, then the relevant window_NN.png sheets. Read the trigger, order, overlap and end state. Cuts and pointer movement also trigger detection. In each window, zero marks the estimated start. Check manifest.json for start_s and sheet_step_ms. A slow fade can continue past motion_ms. Inspect the tail and the next still frames. Use the actual sampling step for precision. Estimate easing from the spacing between positions.

If a small change gets lost, isolate the moving area. Use x, y, width and height in displayed video pixels from the top left. Leave room for the full path. For example, to inspect a narrow strip and keep more of the ending, run

```sh
motion-frames windows "$clip" --region 40 200 280 80 --pad 200 --out "$out/detail"
```

Adjust --threshold for faint changes or noise. Use --fps 60 for a faster source. Long windows can still have a coarser step. Use the full view to check surrounding content. Measure positions in the app when a specific anchor must hold.

For a requested match, run windows on both clips. Align the same event using each clip's start_s as a starting point. Set the span in milliseconds to include both endings.

```sh
motion-frames compare "$reference" "$clip" --ref-start "$ref_s" --impl-start "$impl_s" --duration "$span_ms" --out "$out/pairs.png"
```

Inspect the pairs for the requested properties. Use the user's tolerance where given. Allow for sampling precision. Revise and replay meaningful differences. Report measured timing and uncertainty when relevant.

For a requested project spec, use the project's native duration and curve tokens. Describe each pattern by trigger, properties, order and reduced motion. Document new values only where needed. Link the spec from the repository's rules for motion work.
