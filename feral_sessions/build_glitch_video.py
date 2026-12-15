#!/usr/bin/env python3
"""Build a trippy glitch video: heavy deterministic visual mangling over a glitch audio take.

Visual chain (all time-driven, no randomness between runs):
  hue rotate -> chromashift wave -> rgbashift wave -> frame-smear -> rolling scroll
  -> noise -> brightness pulse -> vignette -> flicker title
"""
from __future__ import annotations

import json
import pathlib
import subprocess

ROOT = pathlib.Path("/opt/data/videos/feral_sessions")
RENDER = pathlib.Path("/opt/data/videos/render")
FFMPEG = "ffmpeg"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

CLIPS = {
    "trippy": RENDER / "strange_attractor_garden.mp4",
    "meltdown": RENDER / "evez_ascii_video.mp4",
}

VISION = (
    "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,"
    "hue=H=2*PI*t/5,"
    "rotate=angle=0.03*sin(t*2.5):c=black:ow=iw:oh=ih,"
    "rgbashift=rh=12:bh=-12,"
    "chromashift=cbh=8:crv=-8,"
    "tmix=frames=5:weights=1 1 1 1 1,"
    "tblend=all_mode=difference:all_opacity=0.35,"
    "crop=w=1280:h=720:x='40*sin(t*3)':y='30*cos(t*2.5)',"
    "noise=alls=34:allf=t+u,"
    "eq=saturation=1.6:contrast=1.15,"
    "vignette=PI/3.6,"
    "drawtext=fontfile=" + FONT + ":text='EVEZ // TRIPPY GLITCH':fontcolor=0x00FF9F:fontsize=44:"
    "x=(w-text_w)/2:y=40:enable='lt(mod(t,1.1),0.85)'"
)


def probe(path: pathlib.Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        text=True,
    )
    return float(json.loads(out)["format"]["duration"])


def build(name: str) -> pathlib.Path:
    audio = ROOT / f"glitch_{name}.mp3"
    clip = CLIPS[name]
    out = ROOT / f"glitch_{name}_video.mp4"
    dur = probe(audio) + 0.8
    subprocess.run(
        [
            FFMPEG, "-y",
            "-stream_loop", "-1", "-i", str(clip),
            "-i", str(audio),
            "-filter_complex", f"[0:v]{VISION}[v]",
            "-map", "[v]", "-map", "1:a",
            "-t", f"{dur:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            str(out),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    return out


if __name__ == "__main__":
    res = {}
    for name in CLIPS:
        p = build(name)
        res[name] = {"path": str(p), "bytes": p.stat().st_size, "seconds": round(probe(p), 2)}
    print(json.dumps(res, indent=2))
