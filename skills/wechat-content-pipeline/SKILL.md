---
name: wechat-content-pipeline
description: >-
  End-to-end WeChat Official Account (微信公众号) content pipeline: picks practical
  trending topics via TrendRadar (MCP, local SQLite, or live hot lists + tech RSS),
  drafts in a hands-on tech-blogger style, runs an automated anti-AI-tone (去 AI 化)
  lint, and renders inline-styled 677px WeChat HTML with an embedded footer QR banner.
  Use when the user asks to 找选题写公众号, 用 TrendRadar 选题成文, 写公众号文章并排版,
  去 AI 味/去 AI 化, 转公众号 HTML, or mentions WeChat article, 推文, 自媒体选题, trending topics.
license: Apache-2.0
compatibility: >-
  Requires Python 3.8+ (standard library only, no pip packages). Live topic fetching
  needs internet access; local SQLite reading, anti-AI linting and HTML rendering
  work fully offline.
metadata:
  author: Cratosw
  version: "1.1.0"
  homepage: "https://github.com/Cratosw/social-post-creator"
---

# 自媒体选题到微信公众号成文流水线

「热点发现 → 选题拍板 → 实战风格成稿 → 去 AI 化体检 → 公众号内联 HTML 排版」五阶段标准工作流。

## 运行约定

- 本文所有路径（`scripts/`、`references/`、`assets/`）均**相对于本 Skill 根目录**（即 `SKILL.md` 所在目录）。执行脚本时请拼接为绝对路径，或先 `cd` 到该目录；输出文件写到用户当前工作区，不要写进 Skill 目录。
- 仅需 Python 3.8+ 标准库。macOS/Linux 若没有 `python` 命令，改用 `python3`；Windows 可用 `py -3`。
- 所有脚本支持 `--help`；失败时输出到 stderr 并返回非 0 退出码。

## 阶段一：选题抓取与筛选

先读 [references/trendradar-guide.md](references/trendradar-guide.md)，按优先级选择数据源：

1. **TrendRadar MCP**（若当前 Agent 已挂载）：调用 `get_latest_news` / `get_trending_topics` / `search_news`，必要时用 `read_article` 核实。
2. **本地 TrendRadar 数据库**（用户提供了 `TrendRadar/output` 路径时）：
   ```bash
   python scripts/fetch_trendradar_topics.py --db-dir "<TrendRadar/output>" --days 2 \
     --keywords "AI,开源,工具,模型,效率" --top 15 --output topics.json
   ```
3. **零部署实时抓取**（默认兜底：NewsNow 热榜 + 7 个科技 RSS 源，每源 ≤ 25 条，单源失败自动跳过）：
   ```bash
   python scripts/fetch_trendradar_topics.py --live --rss \
     --keywords "AI,开源,工具,模型,效率" --top 15 --output topics.json
   ```

打分模型：实用 40% / 相关 27% / 热度 18% / 时效 15%；知乎、B站、科技 RSS 加权，财经平台降权；标题命中「监管/市值/股价/融资/芯片…」等非实用词每个扣 12 分。

**交给用户拍板**：挑 3–5 个「读者能落地动作」的选题，每条列出来源、切入角度（上手实操 / 痛点排雷 / 对比实测 / 避坑拆解）、读者能带走什么、需补充的素材。**用户确认（或已指定主题）后再写。**

## 阶段二：撰写初稿

先读 [references/writing-style-dna.md](references/writing-style-dna.md)。

- **5 段式**：导读（50–100 字痛点 + 解法）→ 一句话定概念 → 分步实操（参数表 / `A → B → C ✅` 流程条 / 可复制提示词或命令 / 能动与别动的边界）→ 实测数据 → 避坑贴士 + `🎯 总结一句话`。
- **事实纪律**：命令、路径、版本号必须准确；**严禁编造实测数据**，缺失时写 `[待补充实测数据/截图]`。
- 保存为 `draft.md`，或按 [references/examples/example-spec.json](references/examples/example-spec.json) 写成 Spec JSON（支持指标卡、表格、提示词卡等组件）。

## 阶段三：去 AI 化体检

先读 [references/anti-ai-checklist.md](references/anti-ai-checklist.md)，再运行：

```bash
python scripts/check_ai_taste.py --input draft.md
```

放行门槛：AI 味评分 ≤ 20、高危词命中 = 0、硬细节 ≥ 6 处/千字。退出码 `2` 表示未通过：按报告位置逐条重写（拆长句、去「首先/其次/最后」、空话换数字、砍鸡汤结尾），**复检通过后才能排版**。

## 阶段四：公众号排版

先读 [references/wechat-style-tokens.md](references/wechat-style-tokens.md)，再渲染：

```bash
# 完整预览版（标题 + 原创徽标 + 作者/日期）
python scripts/render_wechat_article.py --markdown draft.md --output article.html \
  --author "<作者名>" --date "<YYYY年M月D日>" --theme violet

# 正文粘贴版（标题在公众号后台填写，浏览器打开后全选复制即可）
python scripts/render_wechat_article.py --markdown draft.md --output article-body.html --no-header
```

- 也可用 `--spec spec.json` 代替 `--markdown`；主题可选 `violet` / `tech-blue` / `emerald` / `slate`。
- [assets/footer-qr.png](assets/footer-qr.png) 会**自动 base64 内嵌**到文末。替换用 `--footer-qr <path>`；除非用户明确要求，不要加 `--no-footer-qr`。
- 作者名未知时询问用户或省略 `--author`，不要臆造。

## 阶段五：交付核验

1. 确认渲染输出含 `footer_qr=footer-qr.png`，HTML 中无 `<style>` 标签、无残留 `**`（代码块除外）。
2. 同时交付预览版与正文粘贴版。
3. 向用户汇报：切入角度、体检得分、HTML 路径、待补充的实测素材。

## 常见问题

| 现象 | 处理 |
|---|---|
| 实时抓取部分源 `[WARN] ... skipped` | 正常容错，其余源照常参与打分；全部失败时检查网络/代理，或改用 `--db-dir` |
| 候选池里仍有非实用话题 | 追加 `--penalty-keywords "词1,词2"` 或 `--only-matched` |
| 体检反复不过 | 优先处理「高危词」与「长难句」两类；提示词/代码块不参与检测 |
| 粘贴到公众号后样式丢失 | 使用 `--no-header` 版本，在浏览器中打开后全选复制，而不是复制源码 |
