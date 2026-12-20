# 微信公众号排版设计规范（优化版 Style Tokens）

本规范参考 `wechat-article-style` 的视觉基因（灰底白卡、677px 栏宽、紫色 `#7C66F2` 强调色、纯内联样式）并进行系统升级：扩充实战文章常用组件、支持多语义提示框与多色系主题、支持 Markdown/JSON 双输入，并强制保留 `assets/footer-qr.png` 文末关注引导图。

## 1. 相对原版 `wechat-article-style` 的核心优化

1. **移除硬编码外链**：支持通用 `[文字](URL)` 与自动域名识别，不再写死特定项目链接。
2. **扩充 6 种实战组件**：在原有 `p`/`h3`/`note`/`flow`/`img` 基础上，新增：
   - `prompt`：可复制提示词卡片（适配《Windows C盘空间优化》这类带完整 AI Prompt 的干货文）
   - `code`：浅色/深色代码块（等宽字体、横向滚动、不破坏 `**` 运算符）
   - `list`：结构化要点清单（支持 `✅` / 序号 / 圆点样式）
   - `metrics`：核心数据对比卡（如 `16.6GB → 30GB+`、`耗时 15 分钟`、`1072 行代码`）
   - `quote`：金句/结论引用块
   - `table`：轻量参数对比表（纯内联样式，手机端不撑破）
3. **语义化提示框（`note`）**：自动根据开头 Emoji 或 `tone` 字段区分视觉语义：
   - `info`（默认 / `💡`）：主色浅底（如 `#F5F2FF` + `#7C66F2` 竖条）
   - `warn`（`⚠️`）：暖琥珀浅底（`#FFF8EB` + `#D97706` 竖条 + `#92400E` 文字）
   - `tip`（`🎯` / `✅`）：清新绿浅底（`#EFFAF3` + `#059669` 竖条 + `#065F46` 文字）
4. **双输入与全组件 Markdown 语法**：同时支持 `--markdown article.md`（写完直接排）和 `--spec spec.json`（精细控制），且 Markdown 原生支持全部实战组件：
   - 顶部可选 YAML Frontmatter（`title`、`subtitle`、`lead`、`author`、`date`、`theme`、`footer`）
   - 首章前的 `> 引用块`（或 `导读：...`）渲染为导读框；正文中段 `---` 渲染为分隔线，文末 `---` 后 1–3 行短元信息渲染为页脚
   - ```` ```prompt:自定义标题 ```` → 可复制提示词卡；```` ```flow ```` → 流程条；```` ```metrics ````（每行 `标签 | 数值 | 备注`）→ 核心数据对比卡
   - `- [x] 条目` 或 `- ✅ 条目` → `check` 样式清单
5. **微信外链防丢与图片/`assets/footer-qr.png` 深度集成**：
   - 微信公众号后台会屏蔽大多数外部域名的 `<a>` 点击跳转：文内隐藏了域名的外链建议加 `--link-footnotes`，自动在文末生成「参考链接（微信内请复制访问）」编号脚注。
   - 正文图片支持本地路径自动转 base64 内嵌 + 可选灰色居中图注（`caption`）；缺失图片自动在终端 `[WARN]` 提醒。
   - **底部关注图 `assets/footer-qr.png` 默认自动内嵌在页脚下方**（`1080×371` 横幅自适应 `max-width:100%` 居中圆角展示），无需每次手动传参；如需替换传 `--footer-qr <path>`，仅在显式传 `--no-footer-qr` 时才隐藏。

## 2. 色系主题预设（`--theme`）

| 主题名 | 主强调色 | 浅底色 | 提示框文字 | 流程框描边 | 适用题材 |
|---|---|---|---|---|---|
| `violet`（默认） | `#7C66F2` | `#F5F2FF` | `#5A4A9E` | `#E3DBFB` | 通用技术教程、AI 工具（延续 `wechat-article-style`） |
| `tech-blue` | `#2563EB` | `#EFF6FF` | `#1E40AF` | `#BFDBFE` | 系统运维、硬核架构、深度评测 |
| `emerald` | `#059669` | `#ECFDF5` | `#065F46` | `#A7F3D0` | 效率工具、开源推荐、实战清单 |
| `slate` | `#334155` | `#F8FAFC` | `#334155` | `#CBD5E1` | 行业观察、深度评论、趋势复盘 |

## 3. 基础排版令牌

- **页面骨架**：背景 `#F2F2F2`，居中白卡 `max-width:677px; padding:32px 24px 40px; box-shadow:0 0 20px rgba(0,0,0,0.06)`
- **字体栈**：`-apple-system,BlinkMacSystemFont,'Helvetica Neue','PingFang SC','Hiragino Sans GB','Microsoft YaHei UI','Microsoft YaHei',Arial,sans-serif`
- **正文**：`15px / #3E3E3E / line-height:2 / letter-spacing:0.578px / text-align:justify`
- **章节标题（`<section>` 替代 `<h2>`）**：`17px / 700 / 主强调色 / line-height:1.7 / margin:30px 0 14px` + 左侧 3px 圆角竖标装饰（视觉更利落）
- **小标题（`<p>` 替代 `<h3>`）**：`16px / 700 / #262626 / line-height:1.7 / margin:22px 0 10px`
- **页脚 + 二维码引导区**：顶部 `1px solid #EFEFEF` 分隔线 + 13px `#8C8C8C` 居中参考资料 + 居中圆角内嵌 `assets/footer-qr.png`。

## 4. 微信编辑器兼容性铁律

1. **100% 内联样式**：禁止 `<style>` 标签、禁止依赖外部 CSS 或 class 样式。
2. **白名单 HTML 标签**：正文内仅使用 `<section>`、`<p>`、`<span>`、`<strong>`、`<code>`、`<pre>`、`<img>`、`<a>`、`<em>`、`<table>`/`<thead>`/`<tbody>`/`<tr>`/`<th>`/`<td>`、`<br/>`。
3. **正文专属粘贴模式（`--no-header`）**：发布到微信公众号后台时，标题、作者、原创声明在后台 UI 单独填写，此时传 `--no-header` 仅输出 `js_content` 正文（导读 + 章节 + 页脚 + 底部二维码），浏览器打开全选复制即可直接粘贴进微信编辑器不丢样式。
