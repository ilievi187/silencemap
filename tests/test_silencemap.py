import hashlib
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave

from silencemap import formatted, parse_intervals

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "silencemap.py"
RATE = 8000


def command(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, timeout=15)


def make_wave(path, spans):
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        audio = bytearray()
        for seconds, audible in spans:
            for i in range(round(RATE * seconds)):
                sample = int(12000 * math.sin(2 * math.pi * 440 * i / RATE)) if audible else 0
                audio.extend(struct.pack("<h", sample))
        w.writeframes(audio)


class ParserTest(unittest.TestCase):
    def test_parser_ignores_similar_messages_from_other_filters(self):
        actual = parse_intervals(
            "[unrelated @ 0xbeef] silence_start: 12\n"
            "[silencedetect @ 0xf00] silence_start: -1.2e-05\n"
            "[silencedetect @ 0xf00] silence_end: 6.3e-01 | silence_duration: 0.63\n"
            "[Parsed_silencedetect_0 @ 0xf00] silence_start: 2\n"
            "[Parsed_silencedetect_0 @ 0xf00] silence_end: 4.25 | silence_duration: 2.25"
        )
        self.assertEqual(actual, [(0, 0.63), (2, 4.25)])

    def test_incomplete_filter_output_is_not_silently_discarded(self):
        with self.assertRaisesRegex(ValueError, "did not report the end"):
            parse_intervals("[silencedetect @ 0x7] silence_start: 0.5")

    def test_time_format_rolls_over(self):
        self.assertEqual(formatted(3599.9999), "01:00:00.000")

    def test_argument_validation(self):
        for args in [("--noise-db", "nan"), ("--min-duration", "inf"), ("--audio-stream", "-1")]:
            with self.subTest(args=args):
                result = command("none.wav", *args)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, "")


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg needed for integration tests")
class MediaTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def json_result(self, *args):
        p = command(*args, "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, "")
        return json.loads(p.stdout)

    def test_detects_inner_and_trailing_silence_without_changing_input(self):
        source = self.root / "-sample recording.wav"
        make_wave(source, [(0.3, True), (0.6, False), (0.3, True), (0.6, False)])
        initial = hashlib.sha256(source.read_bytes()).digest()
        result = self.json_result(source, "--min-duration", 0.35)
        actual = result["silent_intervals"]
        self.assertEqual(len(actual), 2)
        for seg, start, end in zip(actual, [0.3, 1.2], [0.9, 1.8]):
            self.assertAlmostEqual(seg["start_seconds"], start, delta=0.015)
            self.assertAlmostEqual(seg["end_seconds"], end, delta=0.015)
        self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), initial)
        self.assertEqual(list(self.root.iterdir()), [source])

    def test_does_not_report_persistent_tone_or_short_pause(self):
        source = self.root / "sample.wav"
        make_wave(source, [(0.8, True), (0.1, False), (0.8, True)])
        self.assertEqual(self.json_result(source)["silent_intervals"], [])
        p = command(source)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("No silent intervals", p.stdout)

    def test_fully_silent_file(self):
        source = self.root / "silent.wav"
        make_wave(source, [(1, False)])
        interval, = self.json_result(source)["silent_intervals"]
        self.assertAlmostEqual(interval["start_seconds"], 0)
        self.assertAlmostEqual(interval["end_seconds"], 1, delta=0.015)

    def test_audio_stream_selection_and_invalid_stream(self):
        tone = self.root / "tone.wav"
        silence = self.root / "silence.wav"
        source = self.root / "streams.mkv"
        make_wave(tone, [(0.8, True)])
        make_wave(silence, [(0.8, False)])
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(tone), "-i", str(silence),
                        "-map", "0:a", "-map", "1:a", "-c", "copy", str(source)],
                       capture_output=True, check=True, timeout=12)
        self.assertEqual(self.json_result(source)["silent_intervals"], [])
        result = self.json_result(source, "--audio-stream", 1)
        self.assertEqual(result["audio_stream"], 1)
        self.assertEqual(len(result["silent_intervals"]), 1)
        p = command(source, "--audio-stream", 2, "--json")
        self.assertEqual(p.returncode, 1)
        self.assertEqual(p.stdout, "")
        self.assertIn("could not analyze audio stream 2", p.stderr)


if __name__ == "__main__":
    unittest.main()
