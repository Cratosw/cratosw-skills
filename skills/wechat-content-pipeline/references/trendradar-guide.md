# TrendRadar 选题与热点筛选指南

本项目选题阶段基于开源热点雷达 [TrendRadar](https://github.com/sansan0/TrendRadar)，支持多平台热榜、RSS 订阅与跨平台热度聚合。

## 1. 三种接入模式（按优先级自动选择）

### 模式 A：TrendRadar MCP（已配置 MCP 时首选）
如果当前环境已挂载 TrendRadar MCP Server，直接调用以下工具组合：

1. **拉取当日热点与热词**：
   - `get_latest_news`（默认返回最新一批热榜条目）
   - `get_trending_topics`（获取高频热点话题）
   - `get_latest_rss`（拉取 Hacker News、科技博客等 RSS 源）
2. **按垂直领域定向检索**：
   - `search_news`（输入关键词如 `AI`、`DeepSeek`、`Codex`、`Windows`、`开源`、`效率工具`）
   - `find_related_news`（围绕某个爆点扩展上下文）
3. **趋势与切入点判断**：
   - `analyze_topic_trend`（判断是「刚起势」还是「已过峰值」）
   - `read_article` / `read_articles_batch`（读取原始来源正文核实细节，避免只看标题编造）

> 本地接入 TrendRadar MCP 参考配置（`mcp_config.json`）：
> ```json
> {
>   "mcpServers": {
>     "trendradar": {
>       "command": "uvx",
>       "args": ["TrendRadar"]
>     }
>   }
> }
> ```

### 模式 B：读取本地 TrendRadar 数据库（无需启动 MCP）
TrendRadar 默认将数据写入 `output/news/YYYY-MM-DD.db` 和 `output/rss/YYYY-MM-DD.db`（表结构：`platforms`、`news_items`、`rank_history`、`rss_feeds`、`rss_items`）。

```bash
python scripts/fetch_trendradar_topics.py \
  --db-dir "D:/path/to/TrendRadar/output" \
  --days 2 \
  --keywords "AI,DeepSeek,Claude,Codex,开源,Windows,效率" \
  --top 15 \
  --output topics.json
```

### 模式 C：实时抓取（零部署兜底）
当本机尚未部署 TrendRadar 时，脚本直接复用 TrendRadar 同源的 NewsNow API（`https://newsnow.busiyi.world/api/s`）与 RSS 源实时拉取，并沿用 TrendRadar 的 `expected_domain` 域名安全校验：

```bash
python scripts/fetch_trendradar_topics.py \
  --live \
  --platforms "zhihu,bilibili-hot-search,weibo,toutiao,baidu,wallstreetcn-hot,cls-hot" \
  --rss \
  --keywords "AI,开源,工具,Windows,效率,模型" \
  --top 15 \
  --output topics.json
```

## 2. 选题评分模型（实用性优先 + 惩罚词机制）

脚本按**实用性优先**权重对候选热点进行聚合打分（基础满分 100 分，再扣惩罚分）：

| 维度 | 权重 | 说明 |
|---|---|---|
| **实用性（Practicality）** | **40%** | 评估可落地信号（教程/指南/配置/开源/工具/插件/MCP/CLI/提示词/实测/避坑/工作流），且知乎/B站/科技RSS 享有更高实用基线 |
| **相关性（Relevance）** | **27%** | 命中目标领域关键词及技术/AI/开发/效率核心词 |
| **热度（Popularity）** | **18%** | 跨平台共振度 + 榜单排名，叠加**平台权重系数**：知乎（`1.25x`）、B站与科技 RSS（`1.20x–1.25x`）加权；华尔街见闻、财联社、雅虎财经等财经平台降权（`0.55x`） |
| **时效性（Freshness）** | **15%** | 按 RSS `published_at` 发布时间（12h/24h/48h 衰减）或热榜抓取日期与持续在榜次数计分 |
| **非实用惩罚词（Penalty）** | **-12 分/词** | 标题命中 `监管`、`市值`、`股价`、`马斯克`、`特朗普`、`融资`、`座舱`、`芯片` 等非实用/宏观炒作词，**每命中 1 个扣 12 分**（支持 `--penalty-keywords` 自定义） |

### 内置科技 RSS 源（`scripts/fetch_rss.py`）
每源最多抓取 **25 条**，单源网络超时或解析失败自动跳过，不影响整批抓取：
- **量子位** (`qbitai`)、`InfoQ中文` (`infoq-cn`)、**少数派** (`sspai`)、**TechCrunch AI** (`techcrunch-ai`)、**OpenAI News** (`openai-news`)
- 保留原有 **Hacker News** (`hacker-news`) 与 **阮一峰的网络日志** (`ruanyifeng`)

## 3. 从「热点」到「能写成好文章的选题」

**原则：不追纯八卦和情绪热点，只挑「能给读者落地动作」且通过 HKR 质检的选题。**

### 3.1 选题交集模型与 HKR 质检法

好选题 = **专业/实操领域** + **读者普遍痛点/好奇心** + **当下时间节点**。

在最终向用户推荐前，每个候选选题必须过一遍 **HKR 质检**：
- **H（Happy / 好奇与悬念）**：标题和开头能不能让人产生「然后呢？」「还能这样？」的点开冲动？
- **K（Knowledge / 信息量与可落地性）**：看完能不能带走新认知、具体命令、提示词或避坑边界？
- **R（Resonance / 情绪共鸣）**：能不能戳中读者的真实处境，让人觉得「对对对，我也遇到过」？

> 判定标准：**S 级选题**三项兼备；**及格选题**至少占两项；只占一项时必须调整切入角度，三项皆无则直接放弃。

### 3.2 角色代入法与创意案例锚点

用三个读者视角快速反问，逼出更锋利的切入角：
- **很忙的普通用户**：能不能帮我省时间、解决眼前具体麻烦？（对应**痛点锚点**）
- **爱折腾的技术/工具玩家**：够不够好玩？有没有「卧槽还能这么玩」的骚操作？（对应**炫技点锚点**）
- **在追热点的学习者**：能不能借当下热议的事件/产品，帮我少走弯路、看清真相？（对应**热点锚点**）

### 3.3 交付给用户拍板的 4 要素

向用户呈现 3–5 个候选选题时，每条必须包含：
1. **原始热点 & 来源平台**：标明出处、热度依据及 **HKR 命中项**（如 `H+K+R`）
2. **切入角度与文章原型**（四选一，对应不同写作结构）：
   - **上手实操型**：新工具/新模型怎么配、怎么用（如「DeepSeek V4 Flash + Codex 配置指南」）
   - **痛点排雷 / 调查实验型**：亲自下场排查大家都在吐槽的问题，给出可复制的解法与真实过程（如「Windows C盘空间优化」）
   - **对比实测型**：热议的多个方案/模型，按「逐一展示 + 升番」顺序拿真实任务跑一遍给结论
   - **避坑拆解 / 方法论型**：火了但容易踩坑的玩法或实战心得，讲清学习曲线、什么能动、什么别动
3. **读者带走什么**：一句话说清读完能直接复制的产物（提示词 / 命令 / 配置参数 / 避坑清单 / 今日可执行动作）
4. **所需素材清单**：明确哪些必须来自用户本人（真实截图、命令输出、亲身踩坑经历或个人判断），缺失时提前告知而非编造
