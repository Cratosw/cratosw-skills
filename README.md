# cratosw-skills

[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-agentskills.io-black)](https://agentskills.io) ![License](https://img.shields.io/badge/license-Apache--2.0-blue) ![Python](https://img.shields.io/badge/python-3.8%2B%20stdlib%20only-green)

遵循 [Agent Skills](https://agentskills.io/) 开放标准的微信公众号内容生产 Skill（`wechat-content-pipeline` v1.4.1）：**TrendRadar + HKR 选题（或直接由 PDF/链接/笔记素材切入） → 首次默认个人语料校准 + 素材门禁成稿 → 对抗审稿 + 证据与分布去 AI 体检（一手细节分级、转述比例、句段方差、组件上限、口语轮换、结构序列） → 677px 微信内联 HTML 排版 → 按需推送公众号草稿箱（仅在明确指令下执行）**。纯 Python 标准库，无需 `pip install`。

## 安装

### 方式一：`skills` CLI（推荐，支持 70+ Agent）

```bash
# 交互式：自动检测本机已安装的 Agent
npx skills add Cratosw/cratosw-skills

# 指定 Agent，全局安装
npx skills add Cratosw/cratosw-skills -g -a claude-code -a codex -a cursor -a qoder -a kimi-code-cli -a codebuddy
```

### 方式二：Claude Code 插件市场

```text
/plugin marketplace add Cratosw/cratosw-skills
/plugin install wechat-content-pipeline@cratosw-skills
```

### 方式三：无 Node.js 环境（`install.py`）

```bash
git clone https://github.com/Cratosw/cratosw-skills.git && cd cratosw-skills
python install.py --list-agents                       # 查看支持的 Agent 与路径
python install.py --agent universal --verify          # ~/.agents/skills（Codex/Cursor/Qoder/Kimi Code 等共用）
python install.py --agent claude-code --agent codebuddy --agent iflow --verify
python install.py --agent universal --scope project   # 装到当前项目 ./.agents/skills
python install.py --agent universal --uninstall
```

### 方式四：手动复制

把 [`skills/wechat-content-pipeline/`](skills/wechat-content-pipeline) 整个目录复制到对应 Agent 的 skills 目录：

| Agent | 项目级 | 全局 |
|---|---|---|
| Codex、Cursor、Qoder、Kimi Code CLI、Gemini CLI、GitHub Copilot、OpenCode、Cline、Roo Code、Windsurf、Amp、Qwen Code 等 40+ | `.agents/skills/` | `~/.agents/skills/` |
| Claude Code | `.claude/skills/` | `~/.claude/skills/` |
| CodeBuddy | `.codebuddy/skills/` | `~/.codebuddy/skills/` |
| iFlow CLI | `.iflow/skills/` | `~/.iflow/skills/` |
| Trae / Trae CN | `.trae/skills/` | `~/.trae/skills/` / `~/.trae-cn/skills/` |
| 通义灵码 Lingma | `.lingma/skills/` | `~/.lingma/skills/` |
| Antigravity | `.agents/skills/` | `~/.gemini/config/skills/` |

> 路径来源：[vercel-labs/skills — Supported agents](https://github.com/vercel-labs/skills/blob/main/docs/agents.md)。

## 使用

安装后在 Agent 中直接说：

- 「用 TrendRadar 找今天的选题写一篇公众号文章」
- 「先用 `./my-articles` 里的旧文校准我的写作节奏，再根据这份笔记写公众号长文」
- 「把这篇草稿去 AI 味，排成公众号 HTML，并推送到我的公众号草稿箱」

## 目录结构

```text
skills/wechat-content-pipeline/        # 标准 Skill 包（agentskills.io）
├── SKILL.md                           # frontmatter + 双入口工作流 + 可选语料校准/草稿箱推送
├── scripts/                           # fetch_rss / fetch_trendradar_topics / calibrate_style_profile / check_ai_taste / render_wechat_article / publish_wechat_draft
├── references/                        # 选题+HKR指南、四原型风格 DNA、句法示例库、四层去 AI 清单、排版令牌、校准与草稿箱推送指南、示例 spec
├── assets/footer-qr.png               # 自动内嵌的文末关注图
└── agents/openai.yaml                 # Codex UI 元数据（可选）
.claude-plugin/marketplace.json        # Claude Code 插件市场清单
install.py                             # 无 Node 安装 / 规范校验工具
src/fetch_rss.py                       # 兼容入口（转发到 skill 内脚本）
.github/workflows/validate.yml         # 3 OS × 2 Python 版本自动校验
```

## 开发与校验

```bash
python install.py --validate-only            # frontmatter / 命名 / 引用 / 脚本冒烟 / 去 AI 回归集
python tests/run_regression.py               # 单独跑正反例回归集（反例 >20 分拦截，正例 ≤20 分放行）
# 可选：官方参考校验器
pip install skills-ref && skills-ref validate skills/wechat-content-pipeline
```
