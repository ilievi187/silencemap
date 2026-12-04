# SilenceMap

Find silent sections before editing a podcast, recording, or long video. SilenceMap
scans a local media file using FFmpeg's silencedetect filter and prints the time
ranges. It does not edit the file, write an output file, or upload anything.

## Quick start

Requires Python 3.10+ and FFmpeg on PATH. No Python packages to install.

    python3 silencemap.py recording.wav
    python3 silencemap.py video.mp4 --noise-db -40 --min-duration 0.8 --json
    python3 silencemap.py interview.mkv --audio-stream 1

The default threshold is -35 dBFS and the minimum duration is 0.5 seconds.
Choose the second **audio** stream with --audio-stream 1 (video streams do not
count). For a multi-channel stream, FFmpeg checks for silence across all channels.
Timestamps are relative to the input timeline reported by FFmpeg.

Example JSON:

    {
      "audio_stream": 0,
      "noise_db": -35.0,
      "min_duration_seconds": 0.5,
      "silent_intervals": [
        {"start_seconds": 12.5, "end_seconds": 13.25, "duration_seconds": 0.75}
      ]
    }

A successful scan with no matches prints an empty silent_intervals list in JSON
mode; errors go to standard error and return a nonzero exit code.
A silence match is a threshold measurement, not a recommendation to cut; review
the ranges before using them in an edit.

## Tests

    python3 -m unittest discover -s tests -v

## License and support

MIT. If SilenceMap helps your editing workflow, [Buy Me a
Coffee](https://buymeacoffee.com/aurorauap).
