#!/usr/bin/env python3
"""Episode-agnostic 1080p video renderer (V2).

Features:
- 1080p output (1920x1080, yuv420p, libx264)
- --pilot-seconds (e.g., 30) for pilot-first workflow
- 2x supersampled anti-jitter slow_push / slow_pull Ken Burns + hard cuts
- Optional output_clip video mixing for key shots
- Explicit reuse_of narrative callback resolution
- Bottom-centered bold white text with black outline (Outline=2.8), no box
- Automatic real MP4 midpoint contact sheet via --contact-sheet
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qa_core import (  # noqa: E402
    clip_srt_to_duration,
    dhash,
    ffprobe_duration,
    generate_contact_sheet,
    hamming_distance,
    last_subtitle_end,
    run_cmd,
    select_shots_for_window,
)


def render_still_segment(
    image_path: Path,
    out_mp4: Path,
    duration: float,
    camera: str,
    width: int,
    height: int,
    fps: int,
) -> None:
    """Render a single still image with 2x supersampled anti-jitter Ken Burns motion."""
    frames = max(1, int(round(duration * fps)))
    cam = (camera or "static").lower()

    if cam in ("slow_push", "slow_pull") and frames > 1:
        super_w, super_h = width * 2, height * 2
        if cam == "slow_push":
            z_expr = f"1.0+0.06*(on/{frames - 1})"
        else:
            z_expr = f"1.06-0.06*(on/{frames - 1})"
        vf = (
            f"scale={super_w}:{super_h}:force_original_aspect_ratio=increase,"
            f"crop={super_w}:{super_h},"
            f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s={width}x{height}:fps={fps},"
            f"format=yuv420p"
        )
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(image_path.resolve()),
            "-vf",
            vf,
            "-t",
            f"{duration:.4f}",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(fps),
            str(out_mp4.resolve()),
        ]
    else:
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},fps={fps},format=yuv420p"
        )
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-loop",
            "1",
            "-i",
            str(image_path.resolve()),
            "-vf",
            vf,
            "-t",
            f"{duration:.4f}",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(fps),
            str(out_mp4.resolve()),
        ]
    run_cmd(cmd)


def render_clip_segment(
    clip_path: Path,
    out_mp4: Path,
    duration: float,
    width: int,
    height: int,
    fps: int,
) -> None:
    """Normalize an optional image-to-video output_clip to match 1080p/fps/duration."""
    clip_dur = ffprobe_duration(clip_path)
    pad_dur = max(0.0, duration - clip_dur)
    tpad = f",tpad=stop_mode=clone:stop_duration={pad_dur:.4f}" if pad_dur > 0.02 else ""
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps={fps}{tpad},format=yuv420p"
    )
    run_cmd(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(clip_path.resolve()),
            "-an",
            "-vf",
            vf,
            "-t",
            f"{duration:.4f}",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(fps),
            str(out_mp4.resolve()),
        ]
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Render 1080p legal-story episode video (V2).")
    ap.add_argument("--plan", required=True, type=Path)
    ap.add_argument("--shots-dir", required=True, type=Path)
    ap.add_argument("--audio", required=True, type=Path)
    ap.add_argument("--srt", required=True, type=Path)
    ap.add_argument("--qa", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--pilot-seconds", type=float, default=None, help="Render pilot cut of first N seconds")
    ap.add_argument(
        "--contact-sheet",
        nargs="?",
        const="__AUTO__",
        default=None,
        help="Generate real MP4 midpoint contact sheet (optional explicit output path)",
    )
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--fps", type=int, default=24)
    args = ap.parse_args(argv)

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("ffmpeg and ffprobe are required")

    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    all_shots_by_id = {s["id"]: s for s in plan["shots"]}
    shots = select_shots_for_window(plan["shots"], args.pilot_seconds)

    approved = json.loads(args.qa.read_text(encoding="utf-8"))
    approved_ids = set(approved.get("approved_shots", []))
    if not approved.get("reviewer") or not approved.get("notes"):
        raise ValueError("Visual QA requires non-empty reviewer and notes")
    missing_approval = [s["id"] for s in shots if s["id"] not in approved_ids]
    if missing_approval:
        raise ValueError("Not visually approved: " + ",".join(missing_approval))

    if not args.audio.is_file() or not args.srt.is_file():
        raise FileNotFoundError("Both audio and SRT files are required")

    audio_dur = ffprobe_duration(args.audio)
    sub_text = args.srt.read_text(encoding="utf-8-sig")
    sub_end = last_subtitle_end(sub_text)

    if args.pilot_seconds is None:
        if abs(audio_dur - sub_end) > 1.5:
            raise ValueError(f"Audio {audio_dur:.3f}s and SRT {sub_end:.3f}s out of sync")
        target_dur = audio_dur
        active_srt = sub_text
    else:
        target_dur = min(args.pilot_seconds, audio_dur)
        active_srt = clip_srt_to_duration(sub_text, target_dur)

    if abs(float(shots[0]["start"])) > 0.05:
        raise ValueError("First shot must start at 0.0s")
    for left, right in zip(shots, shots[1:]):
        if abs(float(left["end"]) - float(right["start"])) > 0.06:
            raise ValueError(f"Timeline gap/overlap between {left['id']} and {right['id']}")

    # Validate unique images & explicit reuse_of
    seen_shas: set[str] = set()
    fingerprints: list[int] = []
    resolved_sources: list[tuple[dict, Path, Path | None]] = []
    clip_count = 0
    reuse_count = 0

    for shot in shots:
        reuse_of = shot.get("reuse_of")
        if reuse_of:
            ref = all_shots_by_id.get(reuse_of)
            if not ref:
                raise ValueError(f"Invalid reuse_of {reuse_of} in {shot['id']}")
            img_path = args.shots_dir / ref["output_image"]
            if not img_path.is_file():
                raise FileNotFoundError(f"Missing reused source image: {img_path}")
            reuse_count += 1
        else:
            img_path = args.shots_dir / shot["output_image"]
            if not img_path.is_file():
                raise FileNotFoundError(f"Missing shot image: {img_path}")
            sha = hashlib.sha256(img_path.read_bytes()).hexdigest()
            if sha in seen_shas:
                raise ValueError(f"Undeclared duplicate image in {shot['id']}; set reuse_of explicitly")
            seen_shas.add(sha)
            with Image.open(img_path) as im:
                rgb = im.convert("RGB")
                if min(rgb.size) < 720:
                    raise ValueError(f"Image too small: {img_path}")
                ph = dhash(rgb)
                if any(hamming_distance(ph, old) <= 3 for old in fingerprints):
                    raise ValueError(f"Near-duplicate image in {shot['id']} without reuse_of")
                fingerprints.append(ph)

        clip_rel = shot.get("output_clip")
        clip_path = (args.shots_dir / clip_rel) if clip_rel else None
        if clip_path and clip_path.is_file():
            clip_count += 1
        else:
            clip_path = None
        resolved_sources.append((shot, img_path, clip_path))

    if args.pilot_seconds is None and len(seen_shas) < 15:
        raise ValueError(f"Full episode requires >=15 distinct images (target 25-35), got {len(seen_shas)}")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="lsiv-render-") as tmp:
        temp = Path(tmp)
        seg_dir = temp / "segs"
        seg_dir.mkdir()
        concat_lines: list[str] = []

        for idx, (shot, img_path, clip_path) in enumerate(resolved_sources):
            seg_dur = float(shot["end"]) - float(shot["start"])
            if idx == len(resolved_sources) - 1:
                remaining = target_dur - float(shot["start"])
                if remaining > 0.05:
                    seg_dur = remaining
            if seg_dur <= 0:
                raise ValueError(f"Invalid duration for {shot['id']}")
            seg_path = seg_dir / f"seg_{idx:03d}.mp4"
            if clip_path is not None:
                render_clip_segment(clip_path, seg_path, seg_dur, args.width, args.height, args.fps)
            else:
                render_still_segment(
                    img_path,
                    seg_path,
                    seg_dur,
                    shot.get("camera", "static"),
                    args.width,
                    args.height,
                    args.fps,
                )
            concat_lines.append(f"file 'segs/seg_{idx:03d}.mp4'")

        (temp / "concat.txt").write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
        (temp / "subtitle.srt").write_text(active_srt, encoding="utf-8")

        # Bottom-centered, bold white text, black outline (Outline=2.8), no box (BorderStyle=1, Shadow=0)
        sub_style = (
            "FontName=Noto Sans CJK SC,FontSize=24,Bold=1,Alignment=2,"
            "MarginV=42,BorderStyle=1,Outline=2.8,Shadow=0,"
            "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000"
        )
        run_cmd(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                "concat.txt",
                "-i",
                str(args.audio.resolve()),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-vf",
                f"subtitles=subtitle.srt:force_style='{sub_style}'",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "19",
                "-pix_fmt",
                "yuv420p",
                "-r",
                str(args.fps),
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-t",
                f"{target_dur:.3f}",
                "-movflags",
                "+faststart",
                str(args.output.resolve()),
            ],
            cwd=temp,
        )

    out_dur = ffprobe_duration(args.output)
    if abs(out_dur - target_dur) > 0.6:
        raise RuntimeError(f"Rendered duration {out_dur:.3f}s mismatches target {target_dur:.3f}s")

    contact_sheet_path = None
    if args.contact_sheet is not None:
        cs_out = (
            args.output.with_suffix(".contact-sheet.jpg")
            if args.contact_sheet == "__AUTO__"
            else Path(args.contact_sheet)
        )
        contact_sheet_path = str(generate_contact_sheet(args.output, shots, cs_out))

    report = {
        "episode": plan.get("episode"),
        "mode": "pilot" if args.pilot_seconds is not None else "full",
        "pilot_seconds": args.pilot_seconds,
        "output": str(args.output),
        "resolution": f"{args.width}x{args.height}",
        "fps": args.fps,
        "duration": round(out_dur, 3),
        "target_duration": round(target_dur, 3),
        "shot_count": len(shots),
        "distinct_source_shas": len(seen_shas),
        "reuse_shots": reuse_count,
        "output_clip_shots": clip_count,
        "subtitle_style": "bottom-center bold white, Outline=2.8, no box",
        "camera_engine": "2x supersampled Ken Burns slow_push/slow_pull + hard cuts + optional output_clip",
        "contact_sheet": contact_sheet_path,
        "visual_qa": str(args.qa),
        "result": "RENDERED_WAITING_FOR_HUMAN_WATCH_REVIEW",
    }
    args.output.with_suffix(".render-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
