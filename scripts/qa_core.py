#!/usr/bin/env python3
"""Shared QA, SRT, FFprobe, and contact-sheet utilities for legal-story-image-video V2."""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

from PIL import Image, ImageDraw, ImageFont, ImageOps

SRT_TIME_RE = re.compile(
    r"(\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}[,.]\d{3})"
)

EMPTY_SHOT_FORBIDDEN_TERMS: tuple[str, ...] = (
    "人物",
    "角色",
    "大圆脸",
    "豆豆眼",
    "简笔画",
    "Q版",
    "头身比",
    "发型",
    "光头",
    "短发",
    "盘发",
    "衣着",
    "服装",
    "针织衫",
    "正装",
    "病号服",
    "律师",
    "老人",
    "伴侣",
    "患者",
    "女儿",
    "主角",
    "配角",
    "人物词",
    "person",
    "people",
    "character",
    "human",
    "man",
    "woman",
    "child",
    "crowd",
)


@dataclass(frozen=True)
class SrtCue:
    index: int
    start: float
    end: float
    text: str


def run_cmd(command: Sequence[str | Path], cwd: Path | None = None) -> str:
    proc = subprocess.run(
        [str(c) for c in command],
        cwd=str(cwd) if cwd else None,
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        preview = " ".join(str(c) for c in command[:8])
        raise RuntimeError(f"Command failed ({proc.returncode}) [{preview}]: {proc.stderr[-2500:]}")
    return proc.stdout


def dhash(image: Image.Image) -> int:
    """Compute 64-bit difference hash."""
    pixels = list(ImageOps.grayscale(image).resize((9, 8), Image.Resampling.LANCZOS).getdata())
    result = 0
    for y in range(8):
        for x in range(8):
            result = (result << 1) | int(pixels[y * 9 + x] > pixels[y * 9 + x + 1])
    return result


def hamming_distance(left: int, right: int) -> int:
    return (left ^ right).bit_count()


def detect_3x3_collage(image: Image.Image) -> list[str]:
    """Heuristic: detect sharp straight separators along both 1/3 and 2/3 axes."""
    small = image.convert("RGB").resize((360, 204), Image.Resampling.BILINEAR)
    px = small.load()

    def vertical(x: int) -> float:
        return (
            sum(
                sum(abs(px[x, y][k] - px[x - 1, y][k]) for k in range(3)) / 3.0
                for y in range(0, 204, 3)
            )
            / 68.0
        )

    def horizontal(y: int) -> float:
        return (
            sum(
                sum(abs(px[x, y][k] - px[x, y - 1][k]) for k in range(3)) / 3.0
                for x in range(0, 360, 3)
            )
            / 120.0
        )

    v = [vertical(x) for x in (120, 240)]
    h = [horizontal(y) for y in (68, 136)]
    basex = sorted(vertical(x) for x in (100, 110, 130, 140, 220, 230, 250, 260))[3]
    basey = sorted(horizontal(y) for y in (49, 55, 81, 93, 121, 150, 160, 175))[3]
    if min(v) > max(10.0, basex * 2.4) and min(h) > max(10.0, basey * 2.4):
        return ["suspected_3x3_collage"]
    return []


def parse_timestamp(raw: str) -> float:
    h, m, sec = raw.strip().replace(",", ".").split(":")
    return int(h) * 3600 + int(m) * 60 + float(sec)


def format_timestamp(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    ms = ms_total % 1000
    s_total = ms_total // 1000
    s = s_total % 60
    m_total = s_total // 60
    m = m_total % 60
    h = m_total // 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_srt(srt_text: str) -> list[SrtCue]:
    blocks = re.split(r"\r?\n\s*\r?\n", srt_text.lstrip("\ufeff").strip())
    cues: list[SrtCue] = []
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if len(lines) < 2:
            continue
        time_idx = 0
        cue_index = len(cues) + 1
        if lines[0].isdigit():
            cue_index = int(lines[0])
            time_idx = 1
        if time_idx >= len(lines):
            continue
        match = SRT_TIME_RE.search(lines[time_idx])
        if not match:
            continue
        start = parse_timestamp(match.group(1))
        end = parse_timestamp(match.group(2))
        text = " ".join(lines[time_idx + 1 :]).strip()
        cues.append(SrtCue(index=cue_index, start=start, end=end, text=text))
    if not cues:
        raise ValueError("No valid SRT cues parsed")
    return cues


def last_subtitle_end(srt_text: str) -> float:
    cues = parse_srt(srt_text)
    return max(c.end for c in cues)


def clip_srt_to_duration(srt_text: str, max_seconds: float) -> str:
    cues = parse_srt(srt_text)
    out: list[str] = []
    idx = 1
    for cue in cues:
        if cue.start >= max_seconds:
            break
        clipped_end = min(cue.end, max_seconds)
        if clipped_end <= cue.start:
            continue
        out.append(
            f"{idx}\n{format_timestamp(cue.start)} --> {format_timestamp(clipped_end)}\n{cue.text}\n"
        )
        idx += 1
    return "\n".join(out)


def ffprobe_duration(path: Path) -> float:
    if not shutil.which("ffprobe"):
        raise RuntimeError("ffprobe is required")
    stdout = run_cmd(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(path),
        ]
    )
    return float(json.loads(stdout)["format"]["duration"])


def ffprobe_video_stream(path: Path) -> dict:
    if not shutil.which("ffprobe"):
        raise RuntimeError("ffprobe is required")
    stdout = run_cmd(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,r_frame_rate,codec_name",
            "-of",
            "json",
            str(path),
        ]
    )
    streams = json.loads(stdout).get("streams", [])
    return streams[0] if streams else {}


def select_shots_for_window(shots: Sequence[dict], pilot_seconds: float | None) -> list[dict]:
    if pilot_seconds is None:
        return [dict(s) for s in shots]
    selected: list[dict] = []
    for shot in shots:
        start = float(shot["start"])
        end = float(shot["end"])
        if start >= pilot_seconds:
            break
        copied = dict(shot)
        if end > pilot_seconds:
            copied["end"] = round(pilot_seconds, 3)
            copied["duration"] = round(copied["end"] - start, 3)
        selected.append(copied)
    if not selected:
        raise ValueError(f"No shots found within pilot window {pilot_seconds}s")
    return selected


def generate_contact_sheet(
    video_path: Path,
    shots: Iterable[dict],
    output_path: Path,
    cols: int = 4,
    thumb_size: tuple[int, int] = (480, 270),
) -> Path:
    """Extract midpoint frames from a real rendered MP4 and compose a labeled contact sheet."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required to extract contact-sheet frames")
    shot_list = list(shots)
    if not shot_list:
        raise ValueError("Cannot generate contact sheet for empty shot list")

    video_dur = ffprobe_duration(video_path)
    tw, th = thumb_size
    pad = 12
    label_h = 28
    rows = math.ceil(len(shot_list) / cols)
    canvas_w = cols * (tw + pad) + pad
    canvas_h = rows * (th + label_h + pad) + pad
    sheet = Image.new("RGB", (canvas_w, canvas_h), (24, 26, 30))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()

    with tempfile.TemporaryDirectory(prefix="lsiv-cs-") as tmp:
        tmp_dir = Path(tmp)
        for idx, shot in enumerate(shot_list):
            start = float(shot["start"])
            end = float(shot["end"])
            mid = min(max(0.05, (start + end) / 2.0), max(0.05, video_dur - 0.05))
            frame_path = tmp_dir / f"frame_{idx:03d}.png"
            run_cmd(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-ss",
                    f"{mid:.3f}",
                    "-i",
                    str(video_path.resolve()),
                    "-frames:v",
                    "1",
                    str(frame_path),
                ]
            )
            with Image.open(frame_path) as frame_img:
                thumb = ImageOps.fit(
                    frame_img.convert("RGB"), (tw, th), method=Image.Resampling.LANCZOS
                )
            r = idx // cols
            c = idx % cols
            x = pad + c * (tw + pad)
            y = pad + r * (th + label_h + pad)
            sheet.paste(thumb, (x, y))
            tag = f"{shot['id']} | {mid:.2f}s | {shot.get('camera', 'static')}"
            if shot.get("reuse_of"):
                tag += f" | reuse:{shot['reuse_of']}"
            if shot.get("output_clip"):
                tag += " | clip"
            draw.rectangle([x, y + th, x + tw, y + th + label_h], fill=(38, 41, 48))
            draw.text((x + 8, y + th + 7), tag, fill=(235, 238, 245), font=font)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, quality=92)
    return output_path
