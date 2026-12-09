---
name: legal-story-image-video
description: 用于独立执行 V2 校准的法律故事 AI 生图与 1080p 叙事视频生产工作流（对照 B 站原片 BV1k7no6SECZ），覆盖 SRT 切分初始化、结构化提示词编译、HTML 审片板质检与 2x 超采样慢推拉渲染。严禁与 vibe-motion-private 混用或回退 SVG 贴纸。
---

# 法律故事生图视频工作流（V2）

## 边界约束

- 与 `vibe-motion-private` 完全独立，不调用或修改任何外部视频仓库。
- 严禁回退 SVG 贴纸、透明 PNG 拼贴、九宫格或程序几何底图。
- 不硬编码单一剧集路径或固定镜头数量，所有脚本均面向任意 `episodes/<EP>/`。

## 画风与节奏基准（BV1k7no6SECZ 校准）

执行前先读 [画风宪章 V2](../../../docs/visual-style-bible.md) 与 [透视构图 V2](../../../docs/perspective-and-framing.md)：
- **人物**：1:1.5–1:2（坐姿/中近景）至 1:2.5（站立）大头 Q 版极简二维简笔画；纯白大圆脸、黑豆豆眼、无鼻子、粗黑均匀描边、赛璐璐平涂明暗；男/儿童可光头或极简短发，女性用简单深棕块面发型区分。
- **场景**：高精度电影绘本插画风中国现实场景（弱化纯实拍贴纸感），冷灰/暖黄情绪双色调，强制前景遮挡与环境光染。
- **配比与动态**：约 60% 中景 / 30% 中近景 / 10% 远景空镜；3 分钟视频目标 25–35 张独立主图，允许少量显式 `reuse_of` 叙事呼应；主力为 4–8 秒静帧 2x 超采样防抖慢推拉 + 硬切，仅关键 3–5 镜可选 `output_clip` 图生视频。

## 标准执行步骤

1. **初始化剧集骨架**：运行 `scripts/init_episode.py --episode <EP> --srt <SRT>`，由 SRT 按 4–8 秒切分生成 `scene-plan.json`、`character-manifest.json` 与 `anchors/` 目录说明。
2. **准备锚点参考**：在 `episodes/<EP>/anchors/` 准备画风母图与主要角色定妆锚点图。
3. **编译提示词**：运行 `scripts/build_prompts.py` 生成 `prompts.json` 与 `image-prompts.md`，确认空镜已严格剥离所有人物词。
4. **生图与人工审片**：逐镜生成单幅 16:9 主图（可选对关键 3–5 镜生成 `output_clip`）；运行 `scripts/validate_shot_assets.py --pilot-seconds 30 --html-review` 做自动质检并在单页审片板导出 `visual-qa.json`。
5. **样片优先渲染**：运行 `scripts/render_episode.py --pilot-seconds 30 --contact-sheet` 输出 1080p 样片（底部居中粗体白字黑描边 `Outline=2.8` 无底框字幕）并检查真实 MP4 中点抽帧接触表。
6. **全片渲染与验收**：样片确认无误后移除 `--pilot-seconds` 渲染全片，核对 [交付清单 V2](../../../docs/delivery-checklist.md) 并确保私有音视频与临时文件未被提交进 Git。
