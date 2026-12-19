"""Bound one optional parallel batch against the selected subscription's two windows."""
import argparse
import json
import math
import sys


def room(window, per_item, held, hours):
    if window is None:
        return {"items": 0, "reason": "unknown window"}
    used, cap, remaining = (window[k] for k in ("used", "cap", "remainingHours"))
    if not all(type(v) in (int, float) and math.isfinite(v)
               for v in (used, cap, remaining, per_item, held, hours)):
        raise ValueError("expected finite numeric inputs")
    if not all(0 <= fraction <= 1 for fraction in (used, cap, held)):
        raise ValueError("invalid allowance, reset or estimate")
    if not (0 < per_item <= 1 and 0 < hours <= 24 and remaining > 0):
        raise ValueError("invalid allowance, reset or estimate")
    free = max(0, cap - used - held)
    # Only one horizon per subscription. Unused capacity stays available after the next reading.
    available = free * min(1, hours / remaining)
    return {"items": math.floor(available / per_item + 1e-10),
            "free": round(free, 8), "pacePerHour": round(free / remaining, 8),
            "batch": round(available, 8)}


def size(budget, counts, hours, weekly, session):
    if any(type(n) is not int or n < 0 for n in counts):
        raise ValueError("ready work, worker slots and machine slots must be nonnegative")
    windows = {k: room(budget[k], *values, hours) for k, values in
               (("weekly", weekly), ("session", session))}
    return {"parallelItems": min(*counts, *(v["items"] for v in windows.values())), **windows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("ready", "slots", "machine"):
        parser.add_argument("--"+name, required=True, type=int)
    parser.add_argument("--hours", required=True, type=float)
    for name in ("weekly", "session"):
        parser.add_argument("--"+name, required=True, nargs=2, type=float, metavar=("COST", "HELD"))
    args = parser.parse_args()
    try:
        print(json.dumps(size(json.load(sys.stdin), (args.ready, args.slots, args.machine),
                              args.hours, args.weekly, args.session), allow_nan=False))
    except (TypeError, ValueError, KeyError, OverflowError) as e:
        parser.error(f"skip optional work: {e}")


if __name__ == "__main__":
    main()
