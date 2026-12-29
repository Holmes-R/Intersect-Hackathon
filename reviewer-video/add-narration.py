#!/usr/bin/env python3
"""Create a local English voice-over for the existing reviewer video.

Requires ffmpeg, ffprobe, Python 3, and either espeak-ng or a local Piper voice.
All work is local; the draft and application files are untouched.
"""
from __future__ import annotations

import argparse
import array
import json
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DRAFT = ROOT / "Visit-Companion-Demo-Draft.mp4"
CAPTIONS = ROOT / "Visit-Companion-Captions.srt"
TARGET = ROOT / "Visit-Companion-Demo.mp4"
RATE = 48000
DURATION = 300

def run(*args: str) -> None:
    subprocess.run(args, check=True)

def timestamp(s: str) -> float:
    h, m, rest = s.split(":")
    return int(h) * 3600 + int(m) * 60 + float(rest.replace(",", "."))

def read_blocks() -> list[tuple[float, float, str]]:
    """Join contiguous subtitle cues into the original narration sentences."""
    blocks: list[tuple[float, float, str]] = []
    for cue in re.split(r"\n\s*\n", CAPTIONS.read_text(encoding="utf-8").strip()):
        lines = cue.splitlines()
        start, end = map(timestamp, lines[1].split(" --> "))
        words = " ".join(lines[2:]).strip()
        if blocks and abs(start - blocks[-1][1]) < 0.004:
            a, _, prev = blocks.pop()
            blocks.append((a, end, prev + " " + words))
        else:
            blocks.append((start, end, words))
    return blocks

def probe_duration(path: Path) -> float:
    raw = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "json", str(path),
    ])
    return float(json.loads(raw)["format"]["duration"])

def tempo_filter(ratio: float) -> str:
    # FFmpeg atempo supports separate factors; keep each in 0.5–2.0.
    factors = []
    while ratio > 2:
        factors.append(2.0)
        ratio /= 2
    while ratio < 0.5:
        factors.append(0.5)
        ratio /= 0.5
    factors.append(ratio)
    return ",".join(f"atempo={x:.8f}" for x in factors)

def main() -> None:
    parser = argparse.ArgumentParser(description="Render English narration and mux it into the existing demo.")
    parser.add_argument("--engine", choices=["espeak", "piper"], default="espeak")
    parser.add_argument("--model", type=Path, default=Path.home() / ".local/share/visit-companion-narration/voices/en_US-ryan-medium.onnx")
    parser.add_argument("--output", type=Path, help="Output MP4 (must not already exist)")
    args = parser.parse_args()
    target_video = args.output or (TARGET if args.engine == "espeak" else ROOT / "Visit-Companion-Demo-Neural.mp4")
    target_video = target_video.resolve()
    engine = None
    voice = None
    if args.engine == "piper":
        if not args.model.is_file() or not Path(str(args.model) + ".json").is_file():
            sys.exit(f"Piper model or configuration missing: {args.model}")
        try:
            from piper_tts import PiperVoice
        except ImportError:
            try:
                from piper import PiperVoice
            except ImportError:
                sys.exit("Run with the Python environment where piper-tts is installed.")
        voice = PiperVoice.load(str(args.model))
    else:
        engine = shutil.which("espeak-ng") or shutil.which("espeak")
        if not engine:
            sys.exit("Install espeak-ng first (on CachyOS: sudo pacman -S espeak-ng).")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        sys.exit("Install FFmpeg first.")
    if target_video.exists():
        sys.exit(f"Output already exists: {target_video}. Rename it or choose another output.")
    if abs(probe_duration(DRAFT) - DURATION) > 0.1:
        sys.exit("The video draft is not the expected five-minute export.")
    blocks = read_blocks()
    if not blocks:
        sys.exit("No narration cues found.")
    pcm = array.array("h", [0]) * (RATE * DURATION)
    with tempfile.TemporaryDirectory(prefix="visit-companion-narration-") as d:
        temp = Path(d)
        for i, (start, end, words) in enumerate(blocks, 1):
            raw = temp / f"raw-{i:02d}.wav"
            cooked = temp / f"speech-{i:02d}.wav"
            # Local English voice, deliberate pacing for acronyms and numbers.
            if voice is not None:
                with wave.open(str(raw), "wb") as wav:
                    voice.synthesize_wav(words, wav)
            else:
                assert engine is not None
                run(engine, "-v", "en-us", "-s", "147", "-p", "47", "-a", "100",
                    "-w", str(raw), words)
            available = end - start
            spoken = probe_duration(raw)
            target = max(0.25, available - 0.12)
            ratio = spoken / target
            run("ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af",
                f"{tempo_filter(ratio)},afade=t=in:st=0:d=0.012,"
                f"afade=t=out:st={max(0.0, target-0.025):.5f}:d=0.025,"
                f"atrim=duration={target:.6f},alimiter=limit=0.90:level=0",
                "-ac", "1", "-ar", str(RATE), "-c:a", "pcm_s16le", str(cooked))
            with wave.open(str(cooked), "rb") as wav:
                chunk = array.array("h")
                chunk.frombytes(wav.readframes(wav.getnframes()))
            if sys.byteorder != "little":
                chunk.byteswap()
            point = round(start * RATE)
            count = min(len(chunk), round(available * RATE), len(pcm) - point)
            pcm[point:point + count] = chunk[:count]
            print(f"Narration {i}/{len(blocks)}: {start:.1f}–{end:.1f}s", flush=True)
        output_wav = temp / "narration.wav"
        with wave.open(str(output_wav), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(RATE)
            if sys.byteorder != "little":
                pcm.byteswap()
            wav.writeframes(pcm.tobytes())
        if max(abs(sample) for sample in pcm) < 200:
            sys.exit("Narration appears silent. No final video was created.")
        run("ffmpeg", "-v", "error", "-n", "-i", str(DRAFT), "-i", str(output_wav),
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
            "-af", "loudnorm=I=-16:LRA=7:TP=-1.5", "-ar", str(RATE),
            "-b:a", "128k", "-movflags", "+faststart", "-t", str(DURATION), str(target_video))
    metadata = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name",
        "-of", "json", str(target_video),
    ]))
    if {s["codec_type"] for s in metadata["streams"]} != {"audio", "video"}:
        sys.exit("Final file is missing audio or video.")
    if abs(float(metadata["format"]["duration"]) - DURATION) > 0.1:
        sys.exit("Final video has unexpected duration.")
    run("ffmpeg", "-v", "error", "-i", str(target_video), "-f", "null", "-")
    print(f"Verified five-minute video with English audio: {target_video}")

if __name__ == "__main__":
    main()
