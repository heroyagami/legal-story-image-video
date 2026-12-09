#!/usr/bin/env python3
"""Initialize any new legal-story episode skeleton directly from an SRT file.

Usage:
  python3 scripts/init_episode.py --episode EP002 --srt path/to/subtitles.srt
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qa_core import SrtCue, parse_srt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def group_cues_into_shots(
    cues: list[SrtCue], min_sec: float = 4.0, max_sec: float = 8.0
) -> list[dict]:
    """Group consecutive SRT cues into continuous 4-8s shots with 60/30/10 framing mix."""
    if not cues:
        raise ValueError("SRT contains no cues")

    groups: list[tuple[float, float, list[str]]] = []
    cur_start = 0.0
    cur_end = cues[0].end
    cur_texts: list[str] = [cues[0].text]

    for cue in cues[1:]:
        proposed_dur = cue.end - cur_start
        current_dur = cur_end - cur_start
        if current_dur >= min_sec and proposed_dur > max_sec:
            groups.append((cur_start, cur_end, cur_texts))
            cur_start = cur_end
            cur_end = cue.end
            cur_texts = [cue.text]
        else:
            cur_end = cue.end
            cur_texts.append(cue.text)

    if cur_end > cur_start:
        # Merge an ultra-short trailing fragment into previous group if within max_sec + 1.5s
        if groups and (cur_end - cur_start) < 2.0 and (cur_end - groups[-1][0]) <= max_sec + 1.5:
            prev_s, _, prev_t = groups[-1]
            groups[-1] = (prev_s, cur_end, prev_t + cur_texts)
        else:
            groups.append((cur_start, cur_end, cur_texts))

    # 10-shot cycle: 6 medium (60%), 3 medium_close (30%), 1 wide_empty (10%)
    framing_cycle = [
        "medium",
        "medium",
        "medium_close",
        "medium",
        "wide_empty",
        "medium",
        "medium_close",
        "medium",
        "medium",
        "medium_close",
    ]
    camera_cycle = ["slow_push", "slow_pull"]

    shots: list[dict] = []
    for idx, (start, end, texts) in enumerate(groups, start=1):
        framing = framing_cycle[(idx - 1) % len(framing_cycle)]
        is_empty = framing == "wide_empty"
        tone = "cool_gray" if idx % 2 == 0 else "warm_yellow"
        camera = "static" if is_empty else camera_cycle[(idx - 1) % len(camera_cycle)]
        subtitle_excerpt = " ".join(t for t in texts if t).strip()
        beat = subtitle_excerpt[:28] + ("…" if len(subtitle_excerpt) > 28 else "")
        shots.append(
            {
                "id": f"__EP__-S{idx:03d}",
                "start": round(start, 3),
                "end": round(end, 3),
                "duration": round(end - start, 3),
                "beat": beat or f"镜头 {idx:03d}",
                "subtitle_excerpt": subtitle_excerpt,
                "scene": (
                    "当代中国现实空间的安静远景，冷灰自然天光与建筑纵深层次，留白克制"
                    if is_empty
                    else "当代中国现实生活空间，高精度电影绘本插画风，真实家具材质与环境光影"
                ),
                "tone": tone,
                "framing": framing,
                "posture": "none" if is_empty else ("seated" if framing == "medium_close" else "standing"),
                "roles": [] if is_empty else ["protagonist"],
                "character": "none" if is_empty else "protagonist",
                "camera": camera,
                "foreground_occlusion": (
                    "前景门框或墙角形成空间框景"
                    if is_empty
                    else "桌面、椅背或前景物件形成自然遮挡与接触阴影"
                ),
                "output_image": f"shots/__EP__-S{idx:03d}.png",
                "output_clip": None,
                "reuse_of": None,
                "status": "NOT_GENERATED",
            }
        )
    return shots


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Initialize a new episode skeleton from an SRT file.")
    parser.add_argument("--episode", required=True, help="Episode ID, e.g. EP002 or A152")
    parser.add_argument("--srt", required=True, type=Path, help="Source SRT subtitle file")
    parser.add_argument("--out-dir", type=Path, default=None, help="Output directory (default: episodes/<episode>)")
    parser.add_argument("--min-sec", type=float, default=4.0, help="Target minimum shot duration (default: 4.0)")
    parser.add_argument("--max-sec", type=float, default=8.0, help="Target maximum shot duration (default: 8.0)")
    parser.add_argument("--force", action="store_true", help="Overwrite existing files")
    args = parser.parse_args(argv)

    if not args.srt.is_file():
        raise FileNotFoundError(f"SRT file not found: {args.srt}")

    cues = parse_srt(args.srt.read_text(encoding="utf-8-sig"))
    shots = group_cues_into_shots(cues, min_sec=args.min_sec, max_sec=args.max_sec)
    for shot in shots:
        shot["id"] = shot["id"].replace("__EP__", args.episode)
        shot["output_image"] = shot["output_image"].replace("__EP__", args.episode)

    out_dir = args.out_dir or (ROOT / "episodes" / args.episode)
    plan_path = out_dir / "scene-plan.json"
    if plan_path.exists() and not args.force:
        raise FileExistsError(f"{plan_path} already exists; pass --force to overwrite")

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "anchors").mkdir(exist_ok=True)

    scene_plan = {
        "schema_version": 2,
        "episode": args.episode,
        "style_version": "v2-bv1k7no6secz",
        "style_source": "docs/visual-style-bible.md",
        "last_srt_timestamp": round(cues[-1].end, 3),
        "target_unique_images": {
            "min": 25,
            "max": 35,
            "note": "3-minute target; explicit reuse_of allowed for narrative callbacks",
        },
        "framing_mix_target": {"medium": 0.6, "medium_close": 0.3, "wide_empty": 0.1},
        "anchors": {
            "style_master": "anchors/style-master.png",
            "characters": {"protagonist": "anchors/char-protagonist.png"},
        },
        "shots": shots,
    }
    plan_path.write_text(json.dumps(scene_plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    char_template_path = ROOT / "templates" / "character-manifest.template.json"
    if char_template_path.is_file():
        char_manifest = json.loads(char_template_path.read_text(encoding="utf-8"))
        char_manifest["episode"] = args.episode
    else:
        char_manifest = {"schema_version": 2, "episode": args.episode, "roles": {}}
    (out_dir / "character-manifest.json").write_text(
        json.dumps(char_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    (out_dir / "anchors" / "README.md").write_text(
        f"# {args.episode} 视觉锚点目录\n\n"
        "- `style-master.png`：本期画风母图（电影绘本插画风中国现实场景 + 1:1.5-1:2.5 大头Q版简笔画）。\n"
        "- `char-<role_id>.png`：主要角色定妆锚点图，供生图参考（严禁作为 SVG/PNG 贴纸硬贴进正片）。\n"
        "- 本目录下生成的图片默认受 `.gitignore` 拦截，不提交私有大图至仓库。\n",
        encoding="utf-8",
    )

    (out_dir / "README.md").write_text(
        f"# {args.episode} 剧集工作区\n\n"
        f"- 初始镜头数：{len(shots)}（按 {args.min_sec:g}–{args.max_sec:g} 秒由 SRT 自动切分，总时长 {cues[-1].end:.2f}s）\n"
        "- 下一步：完善 `character-manifest.json` 与 `scene-plan.json`，然后运行 `scripts/build_prompts.py`。\n",
        encoding="utf-8",
    )

    print(
        json.dumps(
            {
                "episode": args.episode,
                "out_dir": str(out_dir),
                "shot_count": len(shots),
                "duration_sec": round(cues[-1].end, 3),
                "empty_shots": sum(1 for s in shots if not s["roles"]),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
