#!/usr/bin/env python3
"""Gate single-shot images before video rendering (V2).

Supports --pilot-seconds, explicit reuse_of narrative callbacks, and
--html-review single-page review board with one-click visual-qa.json export.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
import io
import json
import sys
from pathlib import Path

from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qa_core import detect_3x3_collage, dhash, hamming_distance, select_shots_for_window  # noqa: E402


def encode_thumb_data_uri(image: Image.Image, size: tuple[int, int] = (480, 270)) -> str:
    thumb = ImageOps.fit(image.convert("RGB"), size, method=Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    thumb.save(buf, format="JPEG", quality=82)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def build_html_review(report: dict, thumbs: dict[str, str]) -> str:
    episode = html.escape(str(report.get("episode") or "EPISODE"))
    cards: list[str] = []
    for item in report["shots"]:
        sid = html.escape(item["shot"])
        status = html.escape(item["status"])
        warnings = item.get("warnings") or []
        warn_html = (
            "".join(f'<span class="badge warn">{html.escape(w)}</span>' for w in warnings)
            if warnings
            else '<span class="badge ok">AUTO_CLEAN</span>'
        )
        reuse_badge = (
            f'<span class="badge info">reuse_of: {html.escape(str(item["reuse_of"]))}</span>'
            if item.get("reuse_of")
            else ""
        )
        img_src = thumbs.get(item["shot"], "")
        img_html = (
            f'<img src="{img_src}" alt="{sid}" loading="lazy" />'
            if img_src
            else '<div class="missing-box">MISSING IMAGE</div>'
        )
        default_state = "PASS" if (status in ("PRESENT_UNREVIEWED", "REUSE_OK") and not warnings) else "FAIL"
        cards.append(
            f"""
            <article class="card" data-shot="{sid}" data-state="{default_state}">
              <div class="thumb">{img_html}</div>
              <div class="meta">
                <div class="row"><strong>{sid}</strong><span>{item.get('start', '')}s–{item.get('end', '')}s</span></div>
                <div class="badges">{warn_html}{reuse_badge}<span class="badge muted">{status}</span></div>
                <div class="actions">
                  <button type="button" class="btn pass" onclick="setShot('{sid}','PASS')">PASS</button>
                  <button type="button" class="btn fail" onclick="setShot('{sid}','FAIL')">FAIL</button>
                </div>
              </div>
            </article>
            """
        )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{episode} 视觉审片板（V2）</title>
<style>
  :root {{ --bg:#111318; --panel:#1a1d24; --text:#eef1f6; --muted:#9aa3b2; --ok:#22c55e; --warn:#f59e0b; --fail:#ef4444; --info:#38bdf8; }}
  body {{ margin:0; font-family:system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--text); }}
  header {{ position:sticky; top:0; z-index:10; background:#161922; border-bottom:1px solid #2b3040; padding:14px 20px; display:flex; flex-wrap:wrap; gap:12px; align-items:center; justify-content:space-between; }}
  .controls {{ display:flex; flex-wrap:wrap; gap:10px; align-items:center; }}
  input {{ background:#0f1116; color:var(--text); border:1px solid #30374a; border-radius:6px; padding:7px 10px; }}
  .export-btn {{ background:#f97316; color:#fff; border:0; border-radius:6px; padding:8px 14px; font-weight:600; cursor:pointer; }}
  main {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(320px,1fr)); gap:16px; padding:20px; }}
  .card {{ background:var(--panel); border:2px solid #282d3a; border-radius:10px; overflow:hidden; display:flex; flex-direction:column; }}
  .card[data-state="PASS"] {{ border-color:var(--ok); }}
  .card[data-state="FAIL"] {{ border-color:var(--fail); }}
  .thumb img {{ width:100%; aspect-ratio:16/9; object-fit:cover; display:block; }}
  .missing-box {{ aspect-ratio:16/9; display:flex; align-items:center; justify-content:center; background:#23191d; color:#fca5a5; font-weight:700; }}
  .meta {{ padding:12px; display:flex; flex-direction:column; gap:8px; }}
  .row {{ display:flex; justify-content:space-between; align-items:center; font-size:14px; }}
  .badges {{ display:flex; flex-wrap:wrap; gap:6px; }}
  .badge {{ font-size:11px; padding:2px 7px; border-radius:999px; font-weight:600; }}
  .badge.ok {{ background:#14532d; color:#86efac; }}
  .badge.warn {{ background:#78350f; color:#fde68a; }}
  .badge.info {{ background:#0c4a6e; color:#bae6fd; }}
  .badge.muted {{ background:#272c38; color:var(--muted); }}
  .actions {{ display:flex; gap:8px; margin-top:4px; }}
  .btn {{ flex:1; border:1px solid #343b4e; background:#12151c; color:var(--text); border-radius:6px; padding:6px 0; cursor:pointer; font-weight:600; }}
  .card[data-state="PASS"] .btn.pass {{ background:var(--ok); color:#052e16; border-color:var(--ok); }}
  .card[data-state="FAIL"] .btn.fail {{ background:var(--fail); color:#fff; border-color:var(--fail); }}
</style>
</head>
<body>
<header>
  <div><strong>{episode} 审片板</strong> · 镜头数：{report['planned']} · 自动告警：{report['warning_shots']} · <span id="summary"></span></div>
  <div class="controls">
    <input id="reviewer" placeholder="审核人（必填）" value="曹义德" />
    <input id="notes" placeholder="审片备注" value="V2画风、遮挡与光染人工核验" style="width:240px;" />
    <button type="button" class="export-btn" onclick="exportQA()">一键导出 visual-qa.json</button>
  </div>
</header>
<main>{"".join(cards)}</main>
<script>
function updateSummary() {{
  const cards = [...document.querySelectorAll('.card')];
  const pass = cards.filter(c => c.dataset.state === 'PASS').length;
  const fail = cards.length - pass;
  document.getElementById('summary').textContent = `PASS ${{pass}} / FAIL ${{fail}}`;
}}
function setShot(id, state) {{
  const el = document.querySelector(`.card[data-shot="${{id}}"]`);
  if (el) {{ el.dataset.state = state; updateSummary(); }}
}}
function exportQA() {{
  const reviewer = document.getElementById('reviewer').value.trim() || 'reviewer';
  const notes = document.getElementById('notes').value.trim() || 'Reviewed via HTML review board';
  const cards = [...document.querySelectorAll('.card')];
  const approved_shots = cards.filter(c => c.dataset.state === 'PASS').map(c => c.dataset.shot);
  const rejected_shots = cards.filter(c => c.dataset.state !== 'PASS').map(c => c.dataset.shot);
  const payload = {{ episode: {json.dumps(report.get("episode"))}, reviewer, notes, approved_shots, rejected_shots }};
  const blob = new Blob([JSON.stringify(payload, null, 2) + '\\n'], {{ type: 'application/json' }});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'visual-qa.json';
  a.click();
}}
updateSummary();
</script>
</body>
</html>
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate single-shot assets and optionally emit HTML review board.")
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--asset-root", required=True, type=Path)
    parser.add_argument("--report", default=Path("readiness.json"), type=Path)
    parser.add_argument("--pilot-seconds", type=float, default=None, help="Only validate shots within first N seconds")
    parser.add_argument("--html-review", type=Path, default=None, help="Output path for single-page HTML review board")
    args = parser.parse_args(argv)

    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    all_shots_by_id = {s["id"]: s for s in plan["shots"]}
    target_shots = select_shots_for_window(plan["shots"], args.pilot_seconds)

    root = args.asset_root
    results: list[dict] = []
    seen: list[dict] = []
    thumbs: dict[str, str] = {}

    for shot in target_shots:
        shot_id = shot["id"]
        reuse_of = shot.get("reuse_of")
        record = {
            "shot": shot_id,
            "start": shot.get("start"),
            "end": shot.get("end"),
            "reuse_of": reuse_of,
            "asset": shot.get("output_image") or shot.get("asset"),
            "status": "MISSING",
            "warnings": [],
        }

        if reuse_of:
            ref = all_shots_by_id.get(reuse_of)
            if not ref:
                record["status"] = "INVALID_REUSE"
                record["warnings"].append(f"reuse_target_missing:{reuse_of}")
            else:
                ref_rel = ref.get("output_image") or ref.get("asset")
                ref_path = root / ref_rel if ref_rel else None
                record["asset"] = ref_rel
                if ref_path and ref_path.is_file():
                    record["status"] = "REUSE_OK"
                    if args.html_review:
                        with Image.open(ref_path) as src:
                            thumbs[shot_id] = encode_thumb_data_uri(src)
                else:
                    record["status"] = "MISSING"
                    record["warnings"].append(f"reuse_target_file_missing:{reuse_of}")
            results.append(record)
            continue

        relative = record["asset"]
        if not relative:
            raise ValueError(f"Shot {shot_id} has no output_image/asset")
        path = root / relative
        if path.is_file():
            try:
                with Image.open(path) as src:
                    im = src.convert("RGB")
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                record.update(status="PRESENT_UNREVIEWED", size=list(im.size), sha256=digest)
                if im.width < 1600 or im.height < 900:
                    record["warnings"].append("resolution_too_small")
                if abs(im.width / im.height - 16 / 9) > 0.04:
                    record["warnings"].append("wrong_aspect")
                record["warnings"].extend(detect_3x3_collage(im))
                ph = dhash(im)
                for old in seen:
                    if digest == old["sha"]:
                        record["warnings"].append(f"exact_duplicate:{old['id']}")
                    elif hamming_distance(ph, old["ph"]) <= 3:
                        record["warnings"].append(f"near_duplicate:{old['id']}")
                seen.append({"id": shot_id, "sha": digest, "ph": ph})
                if args.html_review:
                    thumbs[shot_id] = encode_thumb_data_uri(im)
            except Exception as error:
                record.update(status="UNREADABLE", warnings=[str(error)])
        results.append(record)

    present = sum(r["status"] in ("PRESENT_UNREVIEWED", "REUSE_OK") for r in results)
    warnings = sum(bool(r["warnings"]) for r in results)
    report = {
        "episode": plan.get("episode"),
        "pilot_seconds": args.pilot_seconds,
        "planned": len(results),
        "present_or_reused": present,
        "reuse_shots": sum(1 for r in results if r["status"] == "REUSE_OK"),
        "missing": sum(r["status"] == "MISSING" for r in results),
        "warning_shots": warnings,
        "human_review_needed": [
            "1:1.5-1:2.5 大头Q版极简二维简笔画、纯白大圆脸、黑豆豆眼、无鼻子、粗黑均匀描边、赛璐璐平涂",
            "对照 anchors/ 画风母图与角色定妆锚点保持跨镜头一致",
            "高精度电影绘本插画风中国现实场景、冷灰/暖黄情绪双色调、强制前景遮挡与环境光染",
            "16:9 独立完整单镜，无九宫格、无文字/字幕/水印、无 SVG 贴纸感",
        ],
        "visual_pass_count": 0,
        "video_approved": False,
        "shots": results,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.html_review:
        args.html_review.parent.mkdir(parents=True, exist_ok=True)
        args.html_review.write_text(build_html_review(report, thumbs), encoding="utf-8")

    print(
        f"Present/Reused: {present}/{len(results)}; missing: {report['missing']}; "
        f"warnings: {warnings}; html_review: {args.html_review or 'none'}"
    )
    return 0 if present == len(results) and warnings == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
