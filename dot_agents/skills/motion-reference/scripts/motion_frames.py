#!/usr/bin/env python3
"""Turn a UI animation video into frame sheets a model can read.

windows: find the stretches where the picture moves and write one dense,
         time-labelled sheet per stretch, an overview sheet, and manifest.json.
compare: write one sheet of reference/implementation frame pairs taken at the
         same time after each clip's start.
"""

import argparse
import json
import math
import statistics
import subprocess
import sys
from pathlib import Path

TILE_WIDTH = 320
COLUMNS = 6
MAX_TILES = 36
PAIR_COLUMNS = 3
MAX_PAIRS = 18
LABEL = (
    "drawtext=text='{text}':x=6:y=6:fontsize=18:fontcolor=white:"
    "box=1:boxcolor=black@0.6:boxborderw=4"
)


def fail(message):
    sys.exit(f"motion_frames: {message}")


def run(command):
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        fail(f"{command[0]} failed:\n{result.stderr.strip()[-2000:]}")
    return result.stdout


def probe(video):
    if not Path(video).is_file():
        fail(f"no such file: {video}")
    out = run([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,avg_frame_rate:format=duration",
        "-of", "json", str(video),
    ])
    data = json.loads(out)
    if not data.get("streams"):
        fail(f"no video stream in {video}")
    stream = data["streams"][0]
    num, _, den = stream["avg_frame_rate"].partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    if fps <= 0:
        fail(f"cannot read the frame rate of {video}")
    return {
        "width": stream["width"],
        "height": stream["height"],
        "fps": round(fps, 3),
        "duration_s": round(float(data["format"]["duration"]), 3),
    }


def motion_signal(video):
    """Mean absolute luma change against the previous frame, per frame."""
    out = run([
        "ffmpeg", "-hide_banner", "-v", "error", "-i", str(video), "-an",
        "-vf",
        "scale=160:-2,format=gray,tblend=all_mode=difference,signalstats,"
        "metadata=print:key=lavfi.signalstats.YAVG:file=-",
        "-f", "null", "-",
    ])
    samples, time = [], None
    for line in out.splitlines():
        if "pts_time:" in line:
            time = float(line.split("pts_time:")[1].split()[0])
        elif "YAVG=" in line and time is not None:
            samples.append((time, float(line.split("=")[1])))
    if not samples:
        fail(f"no frames decoded from {video}")
    return samples


def find_windows(samples, threshold, merge_gap, pad):
    """Group the moving frames into windows as [start, end, peak].

    A frame that differs from the one before it means the motion began at the
    earlier frame, so a window starts at that earlier frame's time. Windows
    whose padded sheets would overlap are joined.
    """
    windows = []
    for (previous, _), (time, value) in zip(samples, samples[1:]):
        if value < threshold:
            continue
        if windows and previous - windows[-1][1] <= max(merge_gap, 2 * pad):
            windows[-1][1] = time
            windows[-1][2] = max(windows[-1][2], value)
        else:
            windows.append([previous, time, value])
    return windows


def sheet_rate(span, source_fps, limit, tiles):
    """Sampling rate that fits the span into the tile budget."""
    return max(1.0, min(source_fps, limit, tiles / span))


def write_sheet(video, start, span, fps, zero, output):
    """Write one sheet. Tile labels count milliseconds from `zero` seconds in."""
    count = max(1, math.ceil(span * fps))
    rows = math.ceil(count / COLUMNS)
    label = f"%{{eif\\:(t-{zero:.4f})*1000\\:d}} ms"
    filters = (
        f"fps={fps:.4f},scale={TILE_WIDTH}:-2,"
        + LABEL.format(text=label)
        + f",tile={COLUMNS}x{rows}"
    )
    run([
        "ffmpeg", "-hide_banner", "-v", "error", "-y",
        "-ss", f"{start:.4f}", "-t", f"{span:.4f}", "-i", str(video),
        "-vf", filters, "-frames:v", "1", str(output),
    ])
    return count


def cmd_windows(args):
    info = probe(args.video)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    samples = motion_signal(args.video)
    threshold = args.threshold
    if threshold is None:
        threshold = max(0.4, 2 * statistics.median(v for _, v in samples))
    pad = args.pad / 1000
    found = find_windows(samples, threshold, args.merge_gap / 1000, pad)

    overview_fps = sheet_rate(info["duration_s"], info["fps"], 4, MAX_TILES)
    write_sheet(
        args.video, 0, info["duration_s"], overview_fps, 0, out / "overview.png",
    )

    windows = []
    for index, (start, end, peak) in enumerate(found, 1):
        sheet_start = max(0.0, start - pad)
        span = min(info["duration_s"], end + pad) - sheet_start
        fps = sheet_rate(span, info["fps"], args.fps, MAX_TILES)
        name = f"window_{index:02d}.png"
        tiles = write_sheet(
            args.video, sheet_start, span, fps, start - sheet_start, out / name,
        )
        windows.append({
            "index": index,
            "start_s": round(start, 3),
            "end_s": round(end, 3),
            "motion_ms": round((end - start) * 1000),
            "peak_change": round(peak, 2),
            "sheet": name,
            "sheet_step_ms": round(1000 / fps, 1),
            "tiles": tiles,
        })

    manifest = {
        "video": str(Path(args.video).resolve()),
        **info,
        "threshold": round(threshold, 3),
        "pad_ms": args.pad,
        "merge_gap_ms": args.merge_gap,
        "overview": {
            "sheet": "overview.png",
            "sheet_step_ms": round(1000 / overview_fps, 1),
        },
        "windows": windows,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"{len(windows)} windows, threshold {threshold:.2f}, in {out}")
    for window in windows:
        print(
            f"  {window['sheet']}  {window['start_s']:.2f}-{window['end_s']:.2f} s"
            f"  {window['motion_ms']} ms  step {window['sheet_step_ms']} ms"
        )


def cmd_compare(args):
    reference, implementation = probe(args.reference), probe(args.implementation)
    span = args.duration / 1000
    fps = sheet_rate(
        span, min(reference["fps"], implementation["fps"]), args.fps, MAX_PAIRS,
    )
    count = max(1, math.ceil(span * fps))
    rows = math.ceil(count / PAIR_COLUMNS)
    height = TILE_WIDTH
    side = f"fps={fps:.4f},scale=-2:{height},pad=iw+4:ih+4:2:2:white,"
    graph = (
        f"[0:v]{side}" + LABEL.format(text="ref %{eif\\:t*1000\\:d} ms") + "[a];"
        f"[1:v]{side}" + LABEL.format(text="impl") + "[b];"
        f"[a][b]hstack=shortest=1,tile={PAIR_COLUMNS}x{rows}"
    )
    output = Path(args.out)
    output.parent.mkdir(parents=True, exist_ok=True)
    run([
        "ffmpeg", "-hide_banner", "-v", "error", "-y",
        "-ss", f"{args.ref_start:.4f}", "-t", f"{span:.4f}",
        "-i", str(args.reference),
        "-ss", f"{args.impl_start:.4f}", "-t", f"{span:.4f}",
        "-i", str(args.implementation),
        "-filter_complex", graph, "-frames:v", "1", str(output),
    ])
    print(f"{count} pairs, step {1000 / fps:.1f} ms, in {output}")


def main():
    parser = argparse.ArgumentParser(
        description="Turn a UI animation video into frame sheets a model can read.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    windows = commands.add_parser("windows", help="find and sheet the moving stretches")
    windows.add_argument("video")
    windows.add_argument("--out", required=True, help="output directory")
    windows.add_argument("--fps", type=float, default=30, help="highest sheet rate (default 30)")
    windows.add_argument("--threshold", type=float, help="frame change that counts as motion (default: from the video)")
    windows.add_argument("--merge-gap", type=float, default=150, help="join motion closer than this many ms (default 150)")
    windows.add_argument("--pad", type=float, default=100, help="still time kept around each window in ms (default 100)")
    windows.set_defaults(run=cmd_windows)

    compare = commands.add_parser("compare", help="sheet reference and implementation side by side")
    compare.add_argument("reference")
    compare.add_argument("implementation")
    compare.add_argument("--ref-start", type=float, required=True, help="seconds")
    compare.add_argument("--impl-start", type=float, required=True, help="seconds")
    compare.add_argument("--duration", type=float, required=True, help="milliseconds")
    compare.add_argument("--fps", type=float, default=30, help="highest sheet rate (default 30)")
    compare.add_argument("--out", required=True, help="output PNG")
    compare.set_defaults(run=cmd_compare)

    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
