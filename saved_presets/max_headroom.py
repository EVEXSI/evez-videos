#!/usr/bin/env python3
"""max_headroom.py - sinister synthetic TV-host voice with a real stutter edit.

Two passes:
  1. edge-tts dry take  ->  2. stutter pass (slice + repeat, one ffmpeg graph)
     ->  3. broadcast/robot chain (TV-band EQ, audio-rate AM, light crush,
            tight doubler, vibrato, static bed)  ->  4. mp3

Usage:
  python3 max_headroom.py -t "text" -o out.mp3 [--voice en-US-SteffanNeural]
                          [--semis -3.5] [--stutter 0.5] [--static 0.05] [--seed 7]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import random
import subprocess
import tempfile

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"


def probe(path: pathlib.Path) -> float:
    out = subprocess.check_output(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        text=True,
    )
    return float(json.loads(out)["format"]["duration"])


async def synth(text: str, voice: str, path: pathlib.Path) -> None:
    import edge_tts

    await edge_tts.Communicate(text, voice).save(str(path))


def stutter_plan(duration: float, every: float, seed: int) -> list[tuple[float, float]]:
    """Return ordered (start, end) slices: normal speech with short repeats punched in.

    At each stutter point the last ~90 ms is emitted three times (the doubled
    syllable that gives the effect its signature), then speech continues.
    Fully deterministic for a given seed.
    """
    rng = random.Random(seed)
    segs: list[tuple[float, float]] = []
    cursor = 0.0
    stall = 0.085  # slice length to repeat
    while cursor < duration:
        step = every * rng.uniform(0.75, 1.30)
        nxt = min(cursor + step, duration)
        segs.append((cursor, nxt))
        if nxt < duration and nxt - stall > cursor:
            # re-emit the tail of the slice, twice, before moving on
            segs.append((nxt - stall, nxt))
            segs.append((nxt - stall, nxt))
        cursor = nxt
    return segs


def render_stutter(src: pathlib.Path, segs: list[tuple[float, float]], out: pathlib.Path) -> None:
    parts, labels = [], []
    for i, (s, e) in enumerate(segs):
        parts.append(f"[0:a]atrim=start={s:.4f}:end={e:.4f},asetpts=PTS-STARTPTS[s{i}]")
        labels.append(f"[s{i}]")
    graph = ";".join(parts) + ";" + "".join(labels) + f"concat=n={len(segs)}:v=0:a=1[out]"
    subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-i", str(src), "-filter_complex", graph, "-map", "[out]",
         "-c:a", "pcm_s16le", str(out)],
        check=True,
    )


def apply_tempo(src: pathlib.Path, out: pathlib.Path, tempo: float) -> None:
    """Resample speech rate up front so every downstream layer (and the noise bed that is
    sized from the source duration) stays aligned and the tail is not padded with bed."""
    subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-i", str(src), "-af", f"atempo={tempo:.4f}",
         "-c:a", "pcm_s16le", str(out)],
        check=True,
    )


def render_chain(src: pathlib.Path, out: pathlib.Path, semis: float, static: float, speed: float = 1.25) -> None:
    ratio = 2 ** (semis / 12.0)
    chain = (
        f"rubberband=pitch={ratio:.5f},"
        "highpass=f=110,lowpass=f=8200,"
        "equalizer=f=250:t=q:w=1:g=3,equalizer=f=3200:t=q:w=1.2:g=5,equalizer=f=7000:t=q:w=1:g=-6,"
        "tremolo=f=52:d=1.0,"          # audio-rate AM -> robotic ring-mod texture
        "acrusher=bits=8:mode=log:aa=0.7,"
        "aecho=0.8:0.8:8|17:0.35|0.22,"  # tight doubler, metallic
        "vibrato=f=5.2:d=0.28,"         # unstable tape
        "alimiter=limit=0.93,volume=1.25"
    )
    if static > 0:
        subprocess.run(
            [
                FFMPEG, "-y", "-v", "error",
                "-i", str(src),
                "-f", "lavfi", "-i", f"anoisesrc=color=white:amplitude={static}:duration={probe(src):.3f}:sample_rate=44100:seed=11",
                "-filter_complex",
                f"[0:a]{chain}[v];[1:a]highpass=f=2000,volume=0.5[s];"
                f"[v][s]amix=inputs=2:normalize=0:weights=1 1[mix];[mix]loudnorm=I=-16:TP=-1.5:LRA=7[out]",
                "-map", "[out]", "-c:a", "libmp3lame", "-b:a", "192k", str(out),
            ],
            check=True,
        )
    else:
        subprocess.run(
            [FFMPEG, "-y", "-v", "error", "-i", str(src), "-af", chain + ",loudnorm=I=-16:TP=-1.5:LRA=7",
             "-c:a", "libmp3lame", "-b:a", "192k", str(out)],
            check=True,
        )


def render_dub_chain(src: pathlib.Path, out: pathlib.Path, semis: float, static: float, bpm: float) -> None:
    """Phase-shifted choir stack: harmonized detuned copies gated at a musical rate.

    Four pitch-shifted copies (root / +minor third / +fifth / -octave) with small
    delays form a choir; the stack is sped up, phase-shifted, gated at a 1/16-note
    rate so the voice itself becomes the rhythm, then given dub echoes.
    """
    def ratio(x: float) -> float:
        return 2 ** ((semis + x) / 12.0)

    gate = (bpm / 60.0) * 4.0  # 16th notes -> gating frequency in Hz
    # Choir that keeps the words: a chorus-modulated lead (multi-voice illusion via
    # modulated delays, which preserves formants) plus one quiet octave-up sheen with
    # reverb. Pitch-stacking minor thirds/fifths turns speech into chord mush, so it
    # is deliberately not used here.
    graph = (
        "[0:a]asplit=2[a1][a2];"
        f"[a2]rubberband=pitch={ratio(12):.5f},aecho=0.9:0.9:120|240:0.35|0.22,volume=0.18[sheen];"
        "[a1][sheen]amix=inputs=2:normalize=0:weights=1 0.18[stack];"
        "[stack]chorus=0.6:0.9:18|26|40:0.6|0.5|0.35:1.3|0.9|0.6:0.5|0.6|0.4,"
        "aphaser=type=t:speed=0.8:decay=0.6,"
        "aphaseshift=shift=0.9,"
        f"tremolo=f={gate:.3f}:d=0.30,"
        "aecho=0.85:0.85:60|120|240:0.40|0.26|0.16,"
        "crystalizer=i=1.1,"
        "extrastereo=m=1.6,"
        "alimiter=limit=0.94,volume=1.3"
    )
    if static > 0:
        subprocess.run(
            [
                FFMPEG, "-y", "-v", "error",
                "-i", str(src),
                "-f", "lavfi", "-i",
                f"anoisesrc=color=white:amplitude={static}:duration={probe(src):.3f}:sample_rate=44100:seed=11",
                "-filter_complex",
                f"{graph}[v];[1:a]highpass=f=2200,volume=0.45[s];"
                "[v][s]amix=inputs=2:normalize=0:weights=1 1[mix];"
                "[mix]loudnorm=I=-16:TP=-1.5:LRA=7[out]",
                "-map", "[out]", "-c:a", "libmp3lame", "-b:a", "192k", str(out),
            ],
            check=True,
        )
    else:
        subprocess.run(
            [FFMPEG, "-y", "-v", "error", "-i", str(src), "-filter_complex",
             graph + ",loudnorm=I=-16:TP=-1.5:LRA=7[out]", "-map", "[out]",
             "-c:a", "libmp3lame", "-b:a", "192k", str(out)],
            check=True,
        )


def render_dubstep_chain(src: pathlib.Path, out: pathlib.Path, semis: float, static: float,
                         bpm: float, wob: float) -> None:
    """Dubstep built FROM the voice: chopped lead + voice-derived wobble bass + minor harmony.

    Three voice-derived layers, all from the same take:
      lead  - sped up, mid-forward distortion, carries the words (angry)
      bass  - the voice pitched down an octave, lowpassed and LFO-wobbled at `wob` Hz
      sad   - a quiet minor-third copy drenched in reverb (sorrow)
    The 16th/8th-note gate on the mix turns the vocal itself into the rhythm.
    """
    def ratio(x: float) -> float:
        return 2 ** ((semis + x) / 12.0)

    gate = (bpm / 60.0) * 2.0  # 8th notes -> chopping frequency in Hz
    graph = (
        # split one take into many because the same voice feeds every layer
        "[0:a]asplit=3[a1][a2][a3];"
        # lead: faster, angry mid-forward, lightly crushed, keeps the words
        "[a1]equalizer=f=2200:t=q:w=1.2:g=4,equalizer=f=320:t=q:w=1:g=-3,"
        "acompressor=threshold=-20dB:ratio=6:attack=4:release=90,"
        "acrusher=bits=11:mode=log:aa=0.5,"
        "alimiter=limit=0.95[lead];"
        # bass: the voice as the dubstep wobble
        f"[a2]rubberband=pitch={ratio(-12):.5f},"
        "lowpass=f=340,asubboost=boost=8:cutoff=95,"
        f"tremolo=f={wob:.3f}:d=1.0,volume=0.55[bass];"
        # sorrow: quiet minor third, long reverb
        f"[a3]rubberband=pitch={ratio(3):.5f},"
        "aecho=0.9:0.9:200|420:0.35|0.22,volume=0.14[sad];"
        "[lead][bass][sad]amix=inputs=3:normalize=0:weights=1 1 1[mix];"
        "[mix]aphaser=type=t:speed=0.7:decay=0.5,"
        "aphaseshift=shift=0.8,"
        f"tremolo=f={gate:.3f}:d=0.45,"
        "aecho=0.85:0.8:70|140:0.35|0.2,"
        "crystalizer=i=1.0,"
        "extrastereo=m=1.5,"
        "alimiter=limit=0.94,volume=1.25"
    )
    if static > 0:
        subprocess.run(
            [
                FFMPEG, "-y", "-v", "error",
                "-i", str(src),
                "-f", "lavfi", "-i",
                f"anoisesrc=color=white:amplitude={static}:duration={probe(src):.3f}:sample_rate=44100:seed=11",
                "-filter_complex",
                f"{graph}[v];[1:a]highpass=f=2400,volume=0.4[s];"
                "[v][s]amix=inputs=2:normalize=0:weights=1 1[o];"
                "[o]loudnorm=I=-16:TP=-1.5:LRA=7[out]",
                "-map", "[out]", "-c:a", "libmp3lame", "-b:a", "192k", str(out),
            ],
            check=True,
        )
    else:
        subprocess.run(
            [FFMPEG, "-y", "-v", "error", "-i", str(src), "-filter_complex",
             graph + ",loudnorm=I=-16:TP=-1.5:LRA=7[out]", "-map", "[out]",
             "-c:a", "libmp3lame", "-b:a", "192k", str(out)],
            check=True,
        )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-t", "--text")
    ap.add_argument("--input-file", help="read text from this file instead of -t (Hermes TTS provider mode)")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--mode", choices=("maxhead", "dub", "dubstep"), default="maxhead",
                    help="maxhead = sinister host; dub = phase-shifted choir; dubstep = voice-built wobble")
    ap.add_argument("--bpm", type=float, default=150.0, help="dub/dubstep: gating grid")
    ap.add_argument("--wob", type=float, default=5.5, help="dubstep: wobble-bass LFO rate in Hz")
    ap.add_argument("--voice", default="en-CA-LiamNeural",
                    help="default is the lowest-pitched male edge voice measured (F0 ~103 Hz)")
    ap.add_argument("--semis", type=float, default=None,
                    help="pitch offset; default 0 for dubstep (lead unpitched) and -3.5 otherwise")
    ap.add_argument("--stutter", type=float, default=0.5, help="seconds between stutters")
    ap.add_argument("--speed", type=float, default=1.25, help="maxhead: speech rate multiplier")
    ap.add_argument("--static", type=float, default=0.0,
                    help="TV static bed amplitude (default 0 = off; the user asked for no hiss)")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    text = args.text
    if args.input_file:
        text = pathlib.Path(args.input_file).read_text(encoding="utf-8")
    if not text or not text.strip():
        print("no input text (pass -t or --input-file)")
        return 2

    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        dry = pathlib.Path(td) / "dry.mp3"
        asyncio.run(synth(text, args.voice, dry))
        if not dry.exists() or dry.stat().st_size == 0:
            print("edge-tts produced no audio")
            return 2
        dur = probe(dry)
        segs = stutter_plan(dur, args.stutter, args.seed) if args.stutter > 0 else [(0.0, dur)]
        stut = pathlib.Path(td) / "stut.wav"
        render_stutter(dry, segs, stut)
        semis = args.semis if args.semis is not None else (0.0 if args.mode == "dubstep" else -3.5)
        tempo = {"maxhead": args.speed, "dub": 1.20, "dubstep": 1.35}[args.mode]
        if abs(tempo - 1.0) > 1e-6:
            sped = pathlib.Path(td) / "sped.wav"
            apply_tempo(stut, sped, tempo)
            voice_src = sped
        else:
            voice_src = stut
        if args.mode == "dubstep":
            render_dubstep_chain(voice_src, out, semis, args.static, args.bpm, args.wob)
        elif args.mode == "dub":
            render_dub_chain(voice_src, out, semis, args.static, args.bpm)
        else:
            render_chain(voice_src, out, semis, args.static, args.speed)

    print(json.dumps({
        "mode": args.mode, "voice": args.voice, "semitones": semis, "stutter_every_s": args.stutter,
        "static_bed": args.static, "slices": len(segs),
        "path": str(out), "bytes": out.stat().st_size, "seconds": round(probe(out), 2),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
