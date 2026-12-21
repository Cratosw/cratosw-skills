---
name: wechat-content-pipeline
description: >-
  End-to-end WeChat Official Account (微信公众号) content pipeline: picks practical
  trending topics via TrendRadar (MCP, local SQLite, or live hot lists + tech RSS)
  with HKR screening, or turns raw materials (briefs, PDFs, links, transcripts, notes)
  into hands-on tech-blogger drafts with clear human-vs-AI fact boundaries, supports
  optional personal corpus style calibration, runs a 4-layer anti-AI-tone (去 AI 化)
  audit + lint, renders inline-styled 677px WeChat HTML with an embedded footer QR,
  and optionally pushes to WeChat Draft Box ONLY when explicitly requested. Use for
  找选题写公众号, TrendRadar 选题成文, 写公众号文章/续写/扩写, 去 AI 味, 转公众号 HTML,
  or 推送公众号草稿箱. Do NOT use for short posts (小红书/推特/朋友圈) or repo READMEs.
license: Apache-2.0
compatibility: >-
  Requires Python 3.8+ (standard library only, no pip packages). Live topic fetching
  and opt-in WeChat Draft Box pushing need internet access; local SQLite reading,
  corpus calibration, anti-AI linting and HTML rendering work fully offline.
metadata:
  author: Cratosw
  version: "1.4.3"
  homepage: "https://github.com/Cratosw/cratosw-skills"
---

# 自媒体选题到微信公众号成文流水线

「热点发现与 HKR 质检 → 人机边界确认与实战成稿 → 四层去 AI 化体检 → 公众号内联 HTML 排版 → 交付核验」五阶段标准工作流。

> **叙述者纪律**：始终以当前用户本人的第一人称视角写作，不冒充示例作者，不把示例库中的个人经历或典故当成用户事实。

## 运行约定

- 本文所有路径（`scripts/`、`references/`、`assets/`）均**相对于本 Skill 根目录**（即 `SKILL.md` 所在目录）。执行脚本时请拼接为绝对路径，或先 `cd` 到该目录；输出文件写到用户当前工作区，不要写进 Skill 目录。
- 仅需 Python 3.8+ 标准库。macOS/Linux 若没有 `python` 命令，改用 `python3`；Windows 可用 `py -3`。
- 所有脚本支持 `--help`；失败时输出到 stderr 并返回非 0 退出码。
- **快捷入口**：
  - 用户若已自带明确选题或原始素材（PDF、brief、新闻链接、语音转文字、零散笔记或待改写的初稿），跳过热点抓取，直接用 HKR 质检评估角度后进入阶段二。
  - 用户若只要求对已有文本「去 AI 味 / 润色改写」，直接按 [references/de-ai-rewrite-pipeline.md](references/de-ai-rewrite-pipeline.md) 执行四步流水线（清除模板词 → 句式脱模 → 感知升温 → 数据软化），**直接输出润色正文**，不加客套开场白，并按需跑 `check_ai_taste.py` 复检。

## 阶段一：选题抓取与 HKR 筛选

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

定量打分：实用 40% / 相关 27% / 热度 18% / 时效 15%；知乎、B站、科技 RSS 加权，财经平台降权；标题命中「监管/市值/股价/融资/芯片…」等非实用词每个扣 12 分。

定性质检（**HKR 质检法**）：每个推荐选题至少满足 **H（有趣/有悬念）**、**K（有信息量/可落地）**、**R（有情绪共鸣）** 中的两项；只占一项时先调整切入角，三项皆无则淘汰。

**交给用户拍板**：挑 3–5 个「读者能落地动作」的选题，每条列出来源与 HKR 命中项、切入角度与原型（上手实操 / 痛点排雷·调查实验 / 对比实测 / 避坑拆解·方法论）、读者能带走什么、需用户补充的素材。**用户确认（或已指定主题）后再写。**

## 阶段二：默认个人校准、素材门禁与撰写初稿

先读 [references/writing-style-dna.md](references/writing-style-dna.md)，并按需查阅 [references/style-examples.md](references/style-examples.md) 对应片段找节奏标尺（**只学句法与节奏，严禁照搬示例经历与典故**）。

### 2.0 首次默认：个人历史语料校准（节奏锚点）

没有个人节奏锚点，写出来永远是「通用实战派」。检查当前工作区是否已有 `style-profile.json`：
- **首次使用且无 profile 时**：主动向用户收集 2–3 篇过往满意文章（`.md`/`.txt`/`.html`）运行校准，之后每篇在阶段三自动传 `--profile style-profile.json`（详参 [references/wechat-publish-and-calibration.md](references/wechat-publish-and-calibration.md)）：
  ```bash
  python scripts/calibrate_style_profile.py --dir "<历史文章目录>" --output style-profile.json --md-output style-profile.md
  ```
- 仅在用户明确表示「暂无旧文，先用默认基线」时才跳过校准。

### 2.1 素材门禁（先过门禁，再动笔）

动笔前**必须先产出一份 4 项素材清单**并核对来源（编不出来，一编就假）：
- **实测数据**：本人跑出来的具体耗时、前后对比或调用次数
- **报错原文**：真实报错文本、退出码或踩坑现场
- **截图 / 输出**：终端输出或界面截图
- **个人判断**：明确的站队或真实体感

**缺素材时的硬门禁（二选一，禁止「留一堆占位硬写成实战文」或模型伪造实测）**：
1. **停下来等用户补素材**：一次问完，最多 3 个问题；补齐后再写实战/评测文（默认 `--mode hands-on`）。**每一处一手细节必须能对应到用户提供的素材清单条目（原始输出 / 截图 / 真实耗时）**，严禁模型自行编造「我本地跑了 3 次耗时 12 秒」过检；阶段三体检报告会打印命中的一手细节供用户逐条核认。
2. **显式降级为「资料整理型」**：若用户没有一手实测且要求直接基于公开资料写，必须在**标题或导读中明示「资料整理 / 公开案例拆解」**，绝不冒充第一人称实测，阶段三体检改传 `--mode digest`（允许最多 1 处草稿期占位，但最终排版前必须清零）。单一厂商案例在对抗审稿阶段必须补充带后果推演的盲区质疑（禁止只塞一句「原文未披露 XXX」敷衍打卡），且发前必须回查原文一手链接核对型号与数字。

### 2.2 定原型成稿（防套模与组件堆砌）

根据选题从四种实战原型中择一成稿（详参 `writing-style-dna.md`），但**禁止机械照抄默认段落顺序**（至少调换、合并或砍掉一节），且**每篇最多同时使用 2 种流水线组件**（表格、`✅/⚠️` 清单、`🎯 总结一句话`、指标卡、提示词卡、流程条）：
- **上手实操型**：导读（痛点 + 解法）→ 一句话定概念 → 分步实操（参数表 / 命令或提示词 / 能动与别动边界）→ 实测数据 → 避坑贴士。
- **痛点排雷 / 调查实验型**：具体痛点切入 → 亲自排查/实验过程叙事 → 层层递进发现 → 可复制方案与实测对比 → 边界提醒。
- **对比实测型**：真实任务场景 → **逐一展示 + 升番排序**（逐个点评、从弱到强把最炸的留最后）→ 参数/结果对比表 → 明确站队。
- **避坑拆解 / 方法论型**：谦逊铺垫 → 先承认对立面处境合理 → 每节落地今天能执行的动作 → 坦诚说明学习成本与常见失败点。

保存为 `draft.md`，或按 [references/examples/example-spec.json](references/examples/example-spec.json) 写成 Spec JSON。

## 阶段三：对抗审稿 + 证据与分布体检

先按 [references/anti-ai-checklist.md](references/anti-ai-checklist.md) 过一遍四层审校，并**必须执行两步核验**：

1. **对抗审稿（挑刺的同行读者视角）**：切换成不留情面的同行读者，只回答四个问题并逐条写明「已改」或「不改的理由」：
   - **哪段像转述？**（缺一手动作，全在复述官方或报道）
   - **哪句是套话？**（换个主题也能贴的空话、口语套件轮换、强行类比）
   - **删掉哪节不影响阅读？**（为凑结构硬塞的水章节）
   - **如果是单一信源/厂商案例，有没有带具体后果推演的质疑？**（拒绝只写一句「原文未披露 XXX」打卡，必须写清判错/失败怎么兜底、隐藏成本在哪，并核对原文一手链接）
2. **静态证据与分布体检**（已校准时务必带 `--profile style-profile.json`）：

```bash
# 实战/评测文（默认：一手细节 ≥ 3 并打印核对清单、转述 ≤ 30%、组件含表格 ≤ 2 种）
python scripts/check_ai_taste.py --input draft.md --profile style-profile.json

# 显式降级的资料整理型文章（放宽转述至 ≤ 65%，改查拆解者独立判断句 ≥ 2）
python scripts/check_ai_taste.py --input draft.md --mode digest --profile style-profile.json
```

放行门槛：AI 味评分 ≤ 20、高危词 = 0、待补占位 ≤ 1、`hands-on` 模式一手细节 ≥ 3 处（须与素材清单逐条对应）。退出码 `2` 或对抗审稿未过时，严格按 [references/de-ai-rewrite-pipeline.md](references/de-ai-rewrite-pipeline.md) 执行**四步去 AI 润色（清除模板词 → 句式脱模 → 感知升温 → 数据软化）**，**复检通过后才能排版**。

## 阶段四：公众号排版

先读 [references/wechat-style-tokens.md](references/wechat-style-tokens.md)，确认正文已清除所有待补占位（`render_wechat_article.py` 默认遇占位直接报错拦截；预览草稿可传 `--allow-placeholders`），再渲染：

```bash
# 完整预览版（标题 + 原创徽标 + 作者/日期）
python scripts/render_wechat_article.py --markdown draft.md --output article.html \
  --author "<作者名>" --date "<YYYY年M月D日>" --theme violet

# 正文粘贴版（标题在公众号后台填写，含外链时加 --link-footnotes 自动附参考链接，浏览器打开后全选复制即可）
python scripts/render_wechat_article.py --markdown draft.md --output article-body.html --no-header --link-footnotes
```

- `draft.md` 原生支持顶部 YAML Frontmatter、`> 导读`、```` ```prompt:标题 ````、```` ```flow ````、```` ```metrics ````（`标签 | 数值 | 备注`）及 `- ✅` 清单；也可用 `--spec spec.json` 代替 `--markdown`；主题可选 `violet` / `tech-blue` / `emerald` / `slate`。
- **文末二维码首次必确认**：[assets/footer-qr.png](assets/footer-qr.png) 是作者示例图，**首次使用时务必询问用户替换为自己的二维码（`--footer-qr <path>`）或关闭（`--no-footer-qr`）**，避免把别人的二维码发到自己公众号。
- 作者名未知时询问用户或省略 `--author`，不要臆造。

## 阶段五：交付核验

1. 确认渲染输出含 `footer_qr=footer-qr.png`，HTML 中无 `<style>` 标签、无残留 `**`（代码块除外）。
2. 同时交付预览版与正文粘贴版。
3. **精简交付说明**（不附冗长评分表，只交代发前必须知道的事）：
   - 切入角度、体检得分、两版 HTML 路径；
   - 有几处待补标记（`[待补充...]` 或可删除体验占位）；
   - 哪几句是替用户下的判断、哪些数字是推算出来的；
   - 引用公开事实时，仅列出支撑核心结论的 2–3 条关键出处。

## 可选阶段六：推送至微信公众号草稿箱（仅限用户明确要求时）

> **推送铁律**：**默认绝不执行推送！**只有当用户明确要求「推送到公众号 / 上传草稿箱」时才读取 [references/wechat-publish-and-calibration.md](references/wechat-publish-and-calibration.md) 并调用 `publish_wechat_draft.py`。脚本只写入公众号**草稿箱**（自动将内嵌二维码与本地截图上传至微信 `mmbiz.qpic.cn` 图床），绝不直接群发。

```bash
# 1. 先跑离线预检（不发网络请求）
python scripts/publish_wechat_draft.py --markdown draft.md --cover "<封面图路径>" --link-footnotes --dry-run

# 2. 用户确认且已配置 WECHAT_APPID / WECHAT_SECRET（或 --env-file）后正式推入草稿箱
python scripts/publish_wechat_draft.py --markdown draft.md --cover "<封面图路径>" --author "<作者名>" --link-footnotes
```

## 常见问题

| 现象 | 处理 |
|---|---|
| 实时抓取部分源 `[WARN] ... skipped` | 正常容错，其余源照常参与打分；全部失败时检查网络/代理，或改用 `--db-dir` |
| 候选池里仍有非实用话题 | 追加 `--penalty-keywords "词1,词2"` 或 `--only-matched` |
| 体检反复不过 | 优先清除「高危 AI 词」「空泛工具名」「长难句」三类；若为用户真实口癖可用 `calibrate_style_profile.py --allow-words` 校准 |
| 粘贴到公众号后样式丢失 | 使用 `--no-header` 版本，在浏览器中打开后全选复制，而不是复制源码 |
| 推送草稿箱报 `errcode 40164` | 将报错提示中的本机出口 IP 加入「公众号后台 → 设置与开发 → 基本配置 → IP 白名单」 |
