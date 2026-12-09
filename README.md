# Legal Story Image Video｜法律故事生图视频（V2）

这是一个**与 `vibe-motion-private` 完全独立的 AI 生图 / 轻动态叙事视频生产框架**，已对照 B 站原片 **`BV1k7no6SECZ`** 完成 V2 画风与工程校准，支持任意剧集从 SRT 初始化到 1080p 成片渲染的标准化流水线。

## V2 视觉定位（BV1k7no6SECZ 校准）

- **人物**：**1:1.5–1:2（坐姿/中近景）至 1:2.5（站立）大头 Q 版极简二维简笔画**——纯白大圆脸、黑豆豆眼、无鼻子、粗黑均匀描边、赛璐璐平涂明暗；男/儿童可光头或极简短发，女性用简单深棕块面发型区分；**严禁回退 SVG 贴纸**。
- **背景**：优先**高精度电影绘本插画风中国现实场景**（弱化纯实拍贴纸感），冷灰/暖黄情绪双色调，强制前景遮挡与环境光染。
- **节奏与一致**：约 **60% 中景 / 30% 中近景 / 10% 远景空镜**；3 分钟视频目标 **25–35 张**高完成度主图，允许少量显式 `reuse_of` 叙事呼应；引入 `anchors/` 画风母图 + 角色定妆锚点图作参考输入。
- **动态与字幕**：主力为 **4–8 秒静帧 2x 超采样防抖慢推拉**（Ken Burns）+ 硬切，仅关键 3–5 镜可选图生视频（`output_clip`）；字幕为底部居中粗体白字黑描边（`Outline=2.8`）无底框。

## 核心规范与模板

- [画风宪章 V2](docs/visual-style-bible.md) — 全项目最高视觉标准
- [透视、比例与景别规范 V2](docs/perspective-and-framing.md) — 60/30/10 景别与前景遮挡
- [视觉一致性审片标准 V2](docs/reference-style-qa.md) — 必检项与一票否决红线
- [交付审核清单 V2](docs/delivery-checklist.md) — 剧集发布前总检
- [生图与图生视频提示词规范 V2](references/prompts.md) — 人物镜头 / 空镜 / 图生视频模板
- [AI Agent 协作规则](AGENTS.md) 与 [可调用 Skill](.agents/skills/legal-story-image-video/SKILL.md)
- 剧集模板：[分镜模板](templates/scene-plan.template.json) · [角色清单模板](templates/character-manifest.template.json)

## 标准化生产流水线

```bash
pip install -r requirements.txt

# 1. 由 SRT 自动按 4-8 秒切分初始化任意新剧集骨架
python3 scripts/init_episode.py --episode EP001 --srt path/to/subtitles.srt

# 2. 结构化编译 prompts.json + image-prompts.md（空镜自动剥离所有人物词）
python3 scripts/build_prompts.py \
  --plan episodes/EP001/scene-plan.json \
  --characters episodes/EP001/character-manifest.json \
  --out-json episodes/EP001/prompts.json \
  --out-md episodes/EP001/image-prompts.md

# 3. 资产质检 + 生成单页 HTML 审片板（支持 --pilot-seconds 与一键导出 visual-qa.json）
python3 scripts/validate_shot_assets.py \
  --plan episodes/EP001/scene-plan.json \
  --asset-root episodes/EP001 \
  --pilot-seconds 30 \
  --html-review episodes/EP001/review.html

# 4. 30 秒样片优先渲染（1080p、2x 超采样慢推拉、无底框描边字幕 + 真实 MP4 抽帧接触表）
python3 scripts/render_episode.py \
  --plan episodes/EP001/scene-plan.json \
  --shots-dir episodes/EP001 \
  --audio path/to/voice.mp3 \
  --srt path/to/subtitles.srt \
  --qa episodes/EP001/visual-qa.json \
  --pilot-seconds 30 \
  --contact-sheet \
  --output output/EP001_pilot.mp4
```

## 安全与仓库边界

- 本仓库与 `vibe-motion-private` 完全独立，不得跨仓修改。
- `.gitignore` 默认拦截 `*.mp3`、`*.wav`、`*.mp4` 与私有生成素材，避免私有音视频误提交至 Git。
