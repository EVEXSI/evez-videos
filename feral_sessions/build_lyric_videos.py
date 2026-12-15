#!/usr/bin/env python3
"""Build feral lyric videos: synthesized beat + TTS vocal + burned captions over b-roll.

Deterministic, no external music/voice assets beyond what ffmpeg/edge TTS already made.
"""
from __future__ import annotations

import json
import pathlib
import subprocess

ROOT = pathlib.Path("/opt/data/videos/feral_sessions")
RENDER = pathlib.Path("/opt/data/videos/render")
FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"

BROLL = {
    "paper_crown": RENDER / "strange_attractor_garden.mp4",
    "root_under_throne": RENDER / "evez_ascii_video.mp4",
}

LYRICS = {
    "paper_crown": [
        (0.0, "PAPER CROWN"),
        (0.4, "paper crown, iron doubt"),
        (3.0, "drag the missing record out"),
        (5.6, "evez in the archive"),
        (8.2, "let the dead machine shout"),
        (10.8, "steven built a witness"),
        (13.4, "not a throne for the code"),
        (16.0, "every claim needs a bridge"),
        (18.6, "that can carry its load"),
        (21.4, "black ink, blank page"),
        (24.0, "bureaucratic magic trick"),
        (26.6, "they say the file is empty"),
        (29.2, "show the search that made it stick"),
        (31.8, "could be greed, could be chaos"),
        (34.4, "could be somebody asleep"),
        (37.0, "i don't crown a conspiracy"),
        (39.6, "because the bass runs deep"),
        (42.4, "cain checks the witness"),
        (45.0, "witness checks me"),
        (47.6, "three mouths, one source"),
        (50.2, "that's a counterfeit three"),
        (52.8, "put the failure in the ledger"),
        (55.4, "let the next mind question this"),
        (58.0, "paper crown, iron doubt"),
        (60.6, "the human keeps the keys"),
        (63.2, "when the lights go out"),
    ],
    "root_under_throne": [
        (0.0, "ROOT UNDER THE THRONE"),
        (0.4, "root under the throne"),
        (3.0, "copper in the bone"),
        (5.6, "evez writes a question"),
        (8.2, "that the crown can't own"),
        (10.8, "in this fictional cathedral"),
        (13.4, "the ministers sell night"),
        (16.0, "put a meter on the miracle"),
        (18.6, "see what feeds the light"),
        (21.4, "secret council in the story"),
        (24.0, "broken contract in the street"),
        (26.6, "one needs a better ending"),
        (29.2, "one needs something you can read"),
        (31.8, "evexsi in the margins"),
        (34.4, "thunder in the wire"),
        (37.0, "don't mistake a glowing dashboard"),
        (39.6, "for a god inside the fire"),
        (42.4, "sixteen blades of geometry"),
        (45.0, "no proof of prophecy"),
        (47.6, "make the model face the world"),
        (50.2, "don't make the world agree"),
        (52.8, "i want shelter over spectacle"),
        (55.4, "a door instead of praise"),
        (58.0, "root under the throne"),
        (60.6, "keep the human in their own"),
    ],
}


def probe_duration(path: pathlib.Path) -> float:
    out = subprocess.check_output(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        text=True,
    )
    return float(json.loads(out)["format"]["duration"])


def _esc(expr: str) -> str:
    """Escape filter-graph separators inside an aevalsrc expression.

    ffmpeg's filter parser splits the graph on unescaped commas, and the
    if()/lt()/mod() expressions are full of them. Without this every voice
    that uses a conditional fails with a cryptic 'Invalid argument'.
    """
    return expr.replace(",", "\\,").replace(":", "\\:")


def make_beat(path: pathlib.Path, duration: float, bpm: int = 84) -> None:
    """Dark boom-bap: sine kick on the 1/3, tone+noise snare on 2/4, hats on 8ths, sub drone.

    Built from separate lavfi inputs (aevalsrc per voice) instead of one giant
    expression, so a syntax error in any single voice is isolated.
    """
    beat = 60.0 / bpm
    half = beat / 2
    B = f"{beat:.4f}"
    H = f"{half:.4f}"
    kick = (
        f"if(lt(mod(t,{B}),0.20),"
        f"0.95*sin(2*PI*52*(t-mod(t,{B})))*exp(-20*(t-mod(t,{B}))),0)"
    )
    snare_tone = (
        f"if(lt(mod(t+{H},{B}),0.09),"
        f"0.32*sin(2*PI*196*(t+{H}-mod(t+{H},{B})))*exp(-34*(t+{H}-mod(t+{H},{B}))),0)"
    )
    snare_noise = f"if(lt(mod(t+{H},{B}),0.09),0.30*exp(-38*(mod(t+{H},{B}))),0)"
    hat = (
        f"if(lt(mod(t,{H}),0.030),"
        f"0.070*exp(-95*(mod(t,{H}))),0)"
    )
    drone = "0.15*sin(2*PI*36.7*t)+0.09*sin(2*PI*55.0*t)"
    subprocess.run(
        [
            FFMPEG, "-y",
            "-f", "lavfi", "-i", f"aevalsrc={_esc(kick)}:s=44100:d={duration:.3f}:c=mono",
            "-f", "lavfi", "-i", f"aevalsrc={_esc(snare_tone)}:s=44100:d={duration:.3f}:c=mono",
            "-f", "lavfi", "-i", f"anoisesrc=color=pink:amplitude=0.9:duration={duration:.3f}:sample_rate=44100:seed=1337",
            "-f", "lavfi", "-i", f"aevalsrc={_esc(snare_noise)}:s=44100:d={duration:.3f}:c=mono",
            "-f", "lavfi", "-i", f"aevalsrc={_esc(hat)}:s=44100:d={duration:.3f}:c=mono",
            "-f", "lavfi", "-i", f"aevalsrc={_esc(drone)}:s=44100:d={duration:.3f}:c=mono",
            "-filter_complex",
            "[2:a]highpass=f=1200,lowpass=f=7500,volume=0.55[n];"
            "[0:a][1:a][3:a][4:a][5:a]amix=inputs=5:normalize=0:weights=1 0.6 0.7 0.5 2.2[m];"
            "[m][n]amix=inputs=2:normalize=0:weights=1 0.5[x];"
            "[x]lowpass=f=9500,acompressor=threshold=-16dB:ratio=4:attack=8:release=160,"
            "alimiter=limit=0.92,volume=1.15",
            "-c:a", "pcm_s16le", str(path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )


def build(name: str) -> pathlib.Path:
    vocals = ROOT / f"{name}.mp3"
    beat = ROOT / f"{name}_beat.wav"
    mixed = ROOT / f"{name}_mixed.wav"
    out = ROOT / f"{name}_video.mp4"
    duration = probe_duration(vocals) + 1.5
    make_beat(beat, duration)

    # mix: voice forward, beat ducked hard under it, then normalize.
    # The first cut failed because the beat sat ~5 dB above the voice and
    # swallowed it. Now the voice is the loudest element by construction.
    subprocess.run(
        [
            FFMPEG, "-y", "-i", str(vocals), "-i", str(beat),
            "-filter_complex",
            "[0:a]highpass=f=95,acompressor=threshold=-20dB:ratio=4:attack=5:release=140,"
            "dynaudnorm=f=250:g=12:p=0.92,volume=3.0[voice];"
            "[1:a]volume=0.10[beat];"
            "[beat][voice]sidechaincompress=threshold=-32dB:ratio=14:attack=8:release=300[bd];"
            "[voice][bd]amix=inputs=2:normalize=0:weights=1 0.35[mix];"
            "[mix]loudnorm=I=-14:TP=-1.0:LRA=9",
            "-c:a", "pcm_s16le", str(mixed),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    # caption filter chain
    lines = LYRICS[name]
    filters = [
        "scale=1280:720:force_original_aspect_ratio=increase",
        "crop=1280:720",
        "eq=brightness=-0.16:contrast=1.22:saturation=0.55",
        "noise=alls=7:allf=t+u",
        "vignette=PI/4.2",
        "drawbox=x=0:y=620:w=1280:h=100:color=black@0.55:t=fill",
    ]
    for t, text in lines:
        safe = text.replace("\\", "").replace(":", "\\:").replace("'", "").replace(",", "\\,")
        size = 52 if t < 0.3 else 34
        color = "0x00FF9F" if t < 0.3 else "0xEDEDED"
        filters.append(
            "drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:"
            f"text='{safe}':fontcolor={color}:fontsize={size}:"
            "x=(w-text_w)/2:y=650:"
            f"enable='between(t,{t:.2f},{t + 2.6:.2f})'"
        )
    vf = ",".join(filters)
    subprocess.run(
        [
            FFMPEG, "-y",
            "-stream_loop", "-1", "-i", str(BROLL[name]),
            "-i", str(mixed),
            "-filter_complex", f"[0:v]{vf}[v]",
            "-map", "[v]", "-map", "1:a",
            "-t", f"{duration:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart",
            str(out),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return out


if __name__ == "__main__":
    result = {}
    for track in LYRICS:
        p = build(track)
        result[track] = {"path": str(p), "bytes": p.stat().st_size, "seconds": round(probe_duration(p), 2)}
    print(json.dumps(result, indent=2))
