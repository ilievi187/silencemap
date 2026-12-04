#!/usr/bin/env python3
"""Find silent intervals without modifying the source media."""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Sequence

VERSION = "0.1.0"
_EVENT = re.compile(
    r"^\[(?:Parsed_)?silencedetect(?:_\d+)? @ [^\]]+\]\s+"
    r"silence_(start|end):\s+([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
    r"(?=\s|\||$)"
)


def parse_intervals(log: str) -> list[tuple[float, float]]:
    """Parse only the silencedetect filter's aggregate (not per-channel) events."""
    result = []
    start = None
    for line in log.splitlines():
        match = _EVENT.match(line)
        if not match:
            continue
        kind, value = match.groups()
        t = float(value)
        if not math.isfinite(t):
            raise ValueError("FFmpeg reported a non-finite silence timestamp")
        t = max(0.0, t)
        if kind == "start":
            if start is not None:
                raise ValueError("FFmpeg reported overlapping silence starts")
            start = t
        else:
            if start is None or t < start:
                raise ValueError("FFmpeg reported an unmatched silence end")
            if t > start:
                result.append((start, t))
            start = None
    if start is not None:
        raise ValueError("FFmpeg did not report the end of the last silent interval")
    return result


def detect(
    source: Path, noise_db: float, min_duration: float, audio_stream: int
) -> list[tuple[float, float]]:
    # Floating-point arguments are validated before interpolation. The only output is
    # FFmpeg's null muxer. Local-only input disallows network URLs embedded in the media.
    af = f"silencedetect=noise={noise_db:g}dB:d={min_duration:g}"
    try:
        p = subprocess.run(
            [
                "ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-loglevel", "info",
                "-protocol_whitelist", "file", "-i", str(source),
                "-map", f"0:a:{audio_stream}", "-af", af, "-f", "null", "-",
            ],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", check=False,
        )
    except FileNotFoundError as e:
        raise ValueError("FFmpeg not found; install it and make sure ffmpeg is on PATH") from e
    if p.returncode:
        # Keep format/decoder errors actionable without dumping all FFmpeg diagnostics.
        lines = [line.strip() for line in p.stderr.splitlines() if line.strip()]
        detail = "\n".join(lines[-5:]) or f"exit status {p.returncode}"
        raise ValueError(f"FFmpeg could not analyze audio stream {audio_stream}:\n{detail}")
    return parse_intervals(p.stderr)


def formatted(seconds: float) -> str:
    hours, ms = divmod(round(seconds * 1000), 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02}.{ms:03}"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="an existing local audio or video file")
    parser.add_argument("--noise-db", type=float, default=-35.0, metavar="DB",
                        help="silence threshold from -120 to 0 dBFS (default: -35)")
    parser.add_argument("--min-duration", type=float, default=0.5, metavar="SECONDS",
                        help="minimum silent duration, greater than 0 (default: 0.5)")
    parser.add_argument("--audio-stream", type=int, default=0, metavar="INDEX",
                        help="zero-based audio stream index (default: 0)")
    parser.add_argument("--json", action="store_true", help="write JSON to standard output")
    parser.add_argument("--version", action="version", version=f"SilenceMap {VERSION}")
    args = parser.parse_args(argv)
    if not -120 <= args.noise_db <= 0:
        parser.error("--noise-db must be between -120 and 0")
    if not math.isfinite(args.min_duration) or not 0 < args.min_duration <= 86400:
        parser.error("--min-duration must be greater than 0 and no more than 86400 seconds")
    if args.audio_stream < 0:
        parser.error("--audio-stream must be non-negative")
    try:
        source = args.input.expanduser().resolve(strict=True)
        if not source.is_file():
            raise ValueError("input must be a regular local file")
        intervals = detect(source, args.noise_db, args.min_duration, args.audio_stream)
    except (OSError, ValueError) as e:
        print(f"SilenceMap: {e}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({
            "audio_stream": args.audio_stream,
            "noise_db": args.noise_db,
            "min_duration_seconds": args.min_duration,
            "silent_intervals": [
                {"start_seconds": start, "end_seconds": end,
                 "duration_seconds": round(end - start, 9)}
                for start, end in intervals
            ],
        }, indent=2, allow_nan=False))
    elif not intervals:
        print("No silent intervals found.")
    else:
        print("Start         End           Duration")
        for start, end in intervals:
            print(f"{formatted(start)}  {formatted(end)}  {end - start:.3f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
