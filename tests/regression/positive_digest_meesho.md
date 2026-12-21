---
title: 公开案例拆解：Meesho 用 AI 清掉低风险 PR 的两层核验机制
subtitle: 资料整理 · 拆解 mReview 思路、未披露盲区与中小仓库最小骨架
theme: violet
---

> 先说明：这篇是基于 OpenAI 公开客户案例做的资料整理与工程拆解，不冒充本人亲测，发前请对照原文核对模型名与细节。核心想拆清楚一件事：怎么把改文案、补单测这类琐碎 PR 从人工队列里摘出去，同时不把线上搞崩。

## 小团队别上，PR 队列堵车了再看

两三个人的团队每天三五个 PR，拉群喊一声十分钟就看完了。硬接自动审批，光折腾 CI 权限和排查误报就比人工点两下累。

真正需要这套东西的，是团队人一多、PR 队列开始堵车之后。一边是改文案、调常量、补测试这种小改动天天卡审批，另一边是核心业务 PR 没人有空细看。

[OpenAI 公开的 Meesho 客户案例](https://openai.com/business/customer-stories/meesho-code-review-codex) 没打算让 AI 替人审核心架构。它的切入点很窄：**只把低风险 PR 自动清掉，把工程师的精力留给高危改动。**

## 两层分工怎么压噪音，以及案例没说透的盲区

多数团队接 AI 审代码两周就关掉，原因都是把 `git diff` 直接喂给模型让它发评论。上下文不全，模型动不动就猜空指针、挑命名，误报一多所有人直接折叠无视。

Meesho 用 `Codex SDK` 搭的 `mReview` 把审查拆成两层：第一层连同周边代码一起读，分三个专职 Agent 查功能、安全、性能，宁可多记不漏；第二层由独立核验 Agent 顺着调用方翻源码查证，拿不出代码行号和触发路径的疑点当场删掉，只留查实了的 `Blocker` 和 `Warning`。

不过厂商案例天然只报喜。这份公开材料里至少有两块关键数据没有交代：一是低风险判定本身出错的概率有多高——万一改了一行看似无害的配置常量却触发线上限流，靠什么自动熔断回滚；二是多 Agent 串行加源码回溯的 Token 成本和单次耗时到底增加了多少。如果盲目照搬进小团队，成本和误放行风险都得自己先算账。

## 落地边界与最小 CI 骨架

真要在自己仓库试，**永远用白名单放行，别用黑名单兜底**。只把 `docs/`、`tests/`、`locales/` 这类明确低风险目录加进白名单并卡死改动 ≤ 150 行；没写进白名单的目录默认走人工审批。

下面是一段两段式审查提示词（存成 `.github/prompts/pr-review.md`）：

```prompt:📝 两段式 PR 审查与核验提示词
阶段 1：读取 git diff 及改动函数上下 40 行，只查功能逻辑、安全隐患、性能退化，禁止评价代码格式与命名。
阶段 2：回溯调用方核实每条疑点，给不出 文件:行号 与触发路径的直接删除；仅保留 Blocker 与 Warning。
改动超 150 行或涉及鉴权/支付/Migration/CI 时强制标为 HIGH；仅当 LOW 且零问题时输出 AUTO_APPROVE_ELIGIBLE。
```

提示词之外，CI 里必须补一道确定性路径脚本做二次拦截（以下为未在生产仓库实跑的最小骨架）：

```bash
CHANGED_FILES=$(git diff --name-only origin/main...HEAD)
if echo "$CHANGED_FILES" | grep -Ev '^(docs/|tests/|locales/|.*\.md$)' > /dev/null; then
  exit 0
fi
if grep -q "AUTO_APPROVE_ELIGIBLE" review_output.txt; then
  gh pr review "$PR_NUMBER" --approve --body "Allowlisted low-risk PR verified."
fi
```

接 GitHub Actions 时有两个真实权限坑：workflow 里必须开 `permissions: { pull-requests: write }`，否则默认 `GITHUB_TOKEN` 点不了 Approve；如果分支保护限制了审批角色，默认 Bot 审批会被无视，得换成专用 GitHub App token。前两周建议先跑影子模式，只打标签不真调 `--approve`；缩进和类型检查交给 `ESLint`、`Ruff`、`tsc`，别拿大模型 Token 干 Lint 的活。

## 验收口径：盯评论解决率，别盯评论总数

Meesho 首席工程师 Vibin Reddy 在案例里给的指标很实在：**只看评论解决率（Comment Resolution Rate）**。发 3000 条评论没人修毫无意义，采纳率跌破 50% 就得收紧提示词；自动放行的 `LOW` PR 只要引发 1 次线上回滚，立刻把那个目录移出白名单。
