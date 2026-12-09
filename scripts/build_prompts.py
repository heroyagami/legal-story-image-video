#!/usr/bin/env python3
"""Compile structured prompts.json and image-prompts.md from scene-plan.json (V2).

Guarantees that empty shots (no roles / character == 'none') are strictly stripped
of all character terms in both positive and negative prompts.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qa_core import EMPTY_SHOT_FORBIDDEN_TERMS  # noqa: E402

CHARACTER_STYLE_BLOCK = (
    "大头Q版极简二维简笔画，纯白大圆脸、黑色豆豆眼、无鼻子、粗黑均匀描边、赛璐璐平涂明暗；"
    "男/儿童可光头或极简短发，女性用简单深棕块面发型区分"
)
CHARACTER_NEGATIVE = (
    "真人摄影人物、3D塑胶球头、写实鼻子、大眼日漫、SVG矢量贴纸、纯实拍硬贴片、"
    "画面内文字、字幕、水印、Logo、九宫格拼贴、播放器控件"
)
EMPTY_SHOT_NEGATIVE = "文字、字幕、水印、Logo、九宫格拼贴、播放器控件、UI界面、多格分镜"


def is_empty_shot(shot: dict) -> bool:
    if shot.get("is_empty_shot") is True:
        return True
    if shot.get("framing") == "wide_empty":
        return True
    roles = shot.get("roles") or []
    char = str(shot.get("character") or "").strip().lower()
    if len(roles) == 0 and char in ("", "none", "null", "empty"):
        return True
    return False


def strip_character_terms(text: str) -> str:
    cleaned = text
    for term in sorted(EMPTY_SHOT_FORBIDDEN_TERMS, key=len, reverse=True):
        cleaned = re.sub(re.escape(term), "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"[，,、]{2,}", "，", cleaned)
    return cleaned.strip(" ，,、。")


def resolve_tone(shot: dict) -> str:
    tone = str(shot.get("tone") or "").lower()
    scene = str(shot.get("scene") or "")
    if "warm" in tone or "hope" in tone or "warm" in scene or "hope" in scene or "暖" in scene:
        return "暖黄情绪光影"
    return "冷灰情绪光影"


def resolve_proportion(shot: dict) -> str:
    posture = str(shot.get("posture") or "").lower()
    framing = str(shot.get("framing") or "").lower()
    if posture == "standing" or framing in ("wide", "extreme_wide", "full"):
        return "1:2.5（站立全身）"
    return "1:1.5–1:2（坐姿/中近景）"


def resolve_character_desc(shot: dict, manifest: dict | None) -> str:
    parts: list[str] = []
    roles_map = (manifest or {}).get("roles", {})
    for role_id in shot.get("roles") or []:
        if role_id in roles_map:
            r = roles_map[role_id]
            desc = r.get("visual_description") or "，".join(
                x for x in (r.get("hair"), r.get("outfit")) if x
            )
            if desc:
                parts.append(f"{r.get('display_name', role_id)}：{desc}")
    if parts:
        return "；".join(parts)
    fallback = str(shot.get("character_description") or "").strip()
    if fallback:
        return fallback
    return "按本期角色文字卡保持统一大头Q版造型与衣着"


def compile_shot(shot: dict, plan: dict, manifest: dict | None) -> dict:
    shot_id = shot["id"]
    reuse_of = shot.get("reuse_of")
    anchors = plan.get("anchors") or {}
    empty = is_empty_shot(shot)
    tone_label = resolve_tone(shot)

    if reuse_of:
        return {
            "id": shot_id,
            "start": shot["start"],
            "end": shot["end"],
            "is_empty_shot": empty,
            "reuse_of": reuse_of,
            "output_image": shot.get("output_image"),
            "output_clip": shot.get("output_clip"),
            "prompt": "",
            "negative_prompt": "",
            "reference_anchors": [],
            "note": f"叙事呼应复用 {reuse_of}，不重新生图",
        }

    if empty:
        clean_scene = strip_character_terms(str(shot.get("scene") or "当代中国现实空间远景"))
        clean_occlusion = strip_character_terms(
            str(shot.get("foreground_occlusion") or "前景建筑框景与空间纵深")
        )
        prompt = (
            f"16:9 单幅空景，高精度电影绘本插画风当代中国现实空间（弱化纯实拍贴纸感）：{clean_scene}。"
            f"{tone_label}，自然光影与细腻环境材质，{clean_occlusion}，"
            f"景别：远景空镜，纯粹静物与建筑空间，安静克制的叙事氛围。"
        )
        # Hard verification: zero character terms allowed in empty shots
        lowered = prompt.lower()
        leaked = [t for t in EMPTY_SHOT_FORBIDDEN_TERMS if t.lower() in lowered]
        if leaked:
            raise ValueError(f"Empty shot {shot_id} leaked character terms: {leaked}")
        ref_anchors = [anchors["style_master"]] if anchors.get("style_master") else []
        return {
            "id": shot_id,
            "start": shot["start"],
            "end": shot["end"],
            "is_empty_shot": True,
            "reuse_of": None,
            "framing": "wide_empty",
            "camera": shot.get("camera", "static"),
            "output_image": shot.get("output_image"),
            "output_clip": shot.get("output_clip"),
            "reference_anchors": ref_anchors,
            "prompt": prompt,
            "negative_prompt": EMPTY_SHOT_NEGATIVE,
        }

    proportion = resolve_proportion(shot)
    char_desc = resolve_character_desc(shot, manifest)
    occlusion = shot.get("foreground_occlusion") or "前景桌面、椅背或物件自然遮挡，角色带柔和接触阴影与环境光染"
    framing = shot.get("framing") or "medium"
    scene_text = str(shot.get("scene") or "")
    ref_anchors: list[str] = []
    if anchors.get("style_master"):
        ref_anchors.append(anchors["style_master"])
    char_anchors = anchors.get("characters") or {}
    for role_id in shot.get("roles") or []:
        if role_id in char_anchors:
            ref_anchors.append(char_anchors[role_id])

    prompt = (
        f"16:9 单幅电影叙事镜头，高精度电影绘本插画风中国现实场景（弱化纯实拍贴纸感）：{scene_text}。"
        f"{tone_label}，强制前景遮挡与环境光染（{occlusion}）。"
        f"人物采用{proportion}{CHARACTER_STYLE_BLOCK}；"
        f"出场角色：{char_desc}。"
        f"景别：{framing}，人物与家具透视及接触自然融合。只输出单幅无文字完整画面。"
    )
    return {
        "id": shot_id,
        "start": shot["start"],
        "end": shot["end"],
        "is_empty_shot": False,
        "reuse_of": None,
        "framing": framing,
        "camera": shot.get("camera", "slow_push"),
        "roles": shot.get("roles") or [],
        "output_image": shot.get("output_image"),
        "output_clip": shot.get("output_clip"),
        "reference_anchors": ref_anchors,
        "prompt": prompt,
        "negative_prompt": CHARACTER_NEGATIVE,
    }


def render_markdown(compiled: dict) -> str:
    lines = [
        f"# {compiled['episode']} 结构化逐镜提示词（V2）",
        "",
        f"- 风格基线：`{compiled['style_version']}`",
        f"- 总镜头数：{compiled['total_shots']}（独立生图 {compiled['unique_prompt_count']}，空镜 {compiled['empty_shot_count']}，显式复用 {compiled['reuse_count']}）",
        "",
    ]
    for item in compiled["shots"]:
        tag = "空镜" if item["is_empty_shot"] else ("复用" if item["reuse_of"] else item.get("framing", "medium"))
        lines.append(f"## {item['id']}（{item['start']}s–{item['end']}s｜{tag}）")
        lines.append("")
        if item["reuse_of"]:
            lines.append(f"- **叙事复用**：`{item['reuse_of']}`（{item.get('note', '')}）")
            lines.append("")
            continue
        if item["reference_anchors"]:
            lines.append(f"- **参考锚点**：`{', '.join(item['reference_anchors'])}`")
        lines.append(f"- **输出路径**：`{item.get('output_image')}`")
        lines.append(f"- **正向提示词**：{item['prompt']}")
        lines.append(f"- **负向约束**：{item['negative_prompt']}")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile V2 prompts.json and image-prompts.md.")
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--characters", type=Path, default=None)
    parser.add_argument("--out-json", required=True, type=Path)
    parser.add_argument("--out-md", required=True, type=Path)
    args = parser.parse_args(argv)

    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    manifest = (
        json.loads(args.characters.read_text(encoding="utf-8"))
        if args.characters and args.characters.is_file()
        else None
    )

    compiled_shots = [compile_shot(shot, plan, manifest) for shot in plan["shots"]]
    payload = {
        "episode": plan.get("episode"),
        "style_version": plan.get("style_version", "v2-bv1k7no6secz"),
        "total_shots": len(compiled_shots),
        "unique_prompt_count": sum(1 for s in compiled_shots if not s["reuse_of"]),
        "empty_shot_count": sum(1 for s in compiled_shots if s["is_empty_shot"]),
        "reuse_count": sum(1 for s in compiled_shots if s["reuse_of"]),
        "shots": compiled_shots,
    }

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_md.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.out_md.write_text(render_markdown(payload), encoding="utf-8")
    print(
        json.dumps(
            {
                "episode": payload["episode"],
                "total_shots": payload["total_shots"],
                "empty_shots": payload["empty_shot_count"],
                "reuse_shots": payload["reuse_count"],
                "out_json": str(args.out_json),
                "out_md": str(args.out_md),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
