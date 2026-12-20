#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fetch, aggregate, and score trending topics from TrendRadar
(https://github.com/sansan0/TrendRadar) with practicality-first weighting.

Scoring model (total 100 before penalties):
  - Practicality (实用性): 40%
  - Relevance    (相关性): 27%
  - Popularity   (热度)  : 18% (Zhihu/Bilibili & tech RSS boosted; finance platforms downweighted)
  - Freshness    (时效性): 15%
  - Penalty      (惩罚词): -12 points per non-practical keyword hit
                           (default: 监管,市值,股价,马斯克,特朗普,融资,座舱,芯片)

Usage:
  python fetch_trendradar_topics.py --db-dir "D:/TrendRadar/output" --days 2 --keywords "AI,DeepSeek,开源,Windows" --top 15 --output topics.json
  python fetch_trendradar_topics.py --live --rss --keywords "AI,开源,工具,模型,效率" --top 15 --output topics.json
"""

import argparse
import datetime
import glob
import json
import os
import re
import sqlite3
import sys
import time
import urllib.parse
import urllib.request

# Force UTF-8 console output so Chinese never crashes on GBK (Windows) or ASCII (LANG=C) terminals
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Import sibling fetch_rss.py inside the self-contained skill scripts/ folder
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

try:
    from fetch_rss import TECH_RSS_FEEDS, fetch_all_rss
except ImportError:
    TECH_RSS_FEEDS = []
    fetch_all_rss = None

DEFAULT_API_URL = "https://newsnow.busiyi.world/api/s"

DEFAULT_PLATFORMS = {
    "zhihu": ("知乎", "zhihu.com"),
    "bilibili-hot-search": ("bilibili 热搜", "bilibili.com"),
    "weibo": ("微博", "weibo.com"),
    "toutiao": ("今日头条", "toutiao.com"),
    "baidu": ("百度热搜", "baidu.com"),
    "wallstreetcn-hot": ("华尔街见闻", "wallstreetcn.com"),
    "cls-hot": ("财联社热门", "cls.cn"),
    "thepaper": ("澎湃新闻", "thepaper.cn"),
    "douyin": ("抖音", "douyin.com"),
    "ifeng": ("凤凰网", "ifeng.com"),
    "tieba": ("贴吧", "baidu.com"),
}

# Platform multipliers: boost Zhihu / Bilibili / tech RSS; downweight finance platforms
BOOSTED_PLATFORMS = {
    "zhihu": 1.25,
    "bilibili-hot-search": 1.20,
    "qbitai": 1.20,
    "infoq-cn": 1.25,
    "sspai": 1.25,
    "techcrunch-ai": 1.15,
    "openai-news": 1.20,
    "hacker-news": 1.20,
    "ruanyifeng": 1.25,
}
FINANCE_PLATFORMS = {
    "wallstreetcn-hot": 0.55,
    "cls-hot": 0.55,
    "yahoo-finance": 0.55,
}

# Non-practical penalty keywords (-12 points per hit)
DEFAULT_PENALTY_KEYWORDS = [
    "监管", "市值", "股价", "马斯克", "特朗普", "融资", "座舱", "芯片",
]

# Practical / actionable content signals (drives the 40% practicality dimension)
PRACTICAL_STRONG_SIGNALS = [
    "教程", "指南", "配置", "实操", "上手", "实战", "部署", "开源", "github",
    "工具", "插件", "mcp", "cli", "agent", "skill", "提示词", "prompt",
    "脚本", "优化", "排查", "避坑", "评测", "实测", "对比", "平替", "替代",
    "免费", "本地", "工作流", "效率", "技巧", "用法", "怎么用", "如何",
    "插件", "提速", "安装", "api", "sdk", "codex", "claude code", "cursor",
    "how to", "guide", "tutorial", "open source", "open-source", "workflow",
    "benchmark", "tips", "plugin", "release", "launch", "introducing",
]

PRACTICAL_MEDIUM_SIGNALS = [
    "ai", "模型", "deepseek", "claude", "openai", "gpt", "gemini", "python",
    "windows", "mac", "linux", "docker", "vscode", "编程", "开发", "代码",
    "自动化", "神器", "软件", "应用", "更新", "新版", "功能", "体验",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, application/xml, text/xml, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


def normalize_title(title):
    t = title.lower().strip()
    t = re.sub(r"[\s\-_·•|｜,，.。!！?？:：;；\"'“”‘’「」『』【】\[\]()（）《》]+", "", t)
    return t


def title_tokens(title):
    cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", " ", title.lower()).strip()
    tokens = set()
    for word in cleaned.split():
        if re.match(r"^[a-z0-9]+$", word) and len(word) >= 2:
            tokens.add(word)
        else:
            chars = re.findall(r"[\u4e00-\u9fff]", word)
            for i in range(len(chars) - 1):
                tokens.add(chars[i] + chars[i + 1])
    return tokens


def jaccard(a, b):
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter == 0:
        return 0.0
    return inter / float(len(a | b))


def check_domain_safety(url, expected_domain):
    if not url or not expected_domain:
        return True
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        return False
    host = (parsed.hostname or "").lower()
    exp = expected_domain.lower().strip()
    return host == exp or host.endswith("." + exp)


def platform_weight(pid, source_type="platform"):
    if pid in FINANCE_PLATFORMS:
        return FINANCE_PLATFORMS[pid]
    if pid in BOOSTED_PLATFORMS:
        return BOOSTED_PLATFORMS[pid]
    if source_type == "rss":
        return 1.20
    return 0.90


def fetch_from_local_db(db_dir, days=2, platforms_filter=None, include_rss=True):
    """Read news_items and rss_items from TrendRadar's local SQLite databases."""
    items = []
    cutoff = datetime.date.today() - datetime.timedelta(days=max(days - 1, 0))

    news_dir = os.path.join(db_dir, "news")
    news_dbs = sorted(glob.glob(os.path.join(news_dir, "*.db")), reverse=True)
    if not news_dbs:
        news_dbs = sorted(glob.glob(os.path.join(db_dir, "*.db")), reverse=True)

    for db_path in news_dbs:
        stem = os.path.splitext(os.path.basename(db_path))[0]
        try:
            db_date = datetime.date.fromisoformat(stem)
            if db_date < cutoff:
                continue
        except ValueError:
            pass

        try:
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "news_items" not in tables:
                conn.close()
                continue

            sql = """
                SELECT n.title, n.platform_id, COALESCE(p.name, n.platform_id) AS platform_name,
                       n.rank, n.url, n.mobile_url, n.crawl_count, n.first_crawl_time, n.last_crawl_time
                FROM news_items n
                LEFT JOIN platforms p ON n.platform_id = p.id
            """
            for row in cur.execute(sql):
                pid = row["platform_id"]
                if platforms_filter and pid not in platforms_filter:
                    continue
                items.append({
                    "title": (row["title"] or "").strip(),
                    "platform_id": pid,
                    "platform_name": row["platform_name"] or pid,
                    "rank": int(row["rank"] or 50),
                    "url": row["url"] or row["mobile_url"] or "",
                    "summary": "",
                    "published_at": "",
                    "crawl_count": int(row["crawl_count"] or 1),
                    "source_type": "platform",
                    "date": stem,
                })
            conn.close()
        except Exception as exc:
            sys.stderr.write("[WARN] Failed reading {}: {}\n".format(db_path, exc))

    if include_rss:
        rss_dir = os.path.join(db_dir, "rss")
        for db_path in sorted(glob.glob(os.path.join(rss_dir, "*.db")), reverse=True):
            stem = os.path.splitext(os.path.basename(db_path))[0]
            try:
                db_date = datetime.date.fromisoformat(stem)
                if db_date < cutoff:
                    continue
            except ValueError:
                pass
            try:
                conn = sqlite3.connect(db_path)
                conn.row_factory = sqlite3.Row
                cur = conn.cursor()
                tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "rss_items" not in tables:
                    conn.close()
                    continue
                sql = """
                    SELECT r.title, r.feed_id, COALESCE(f.name, r.feed_id) AS feed_name,
                           r.url, r.summary, r.published_at, r.crawl_count
                    FROM rss_items r
                    LEFT JOIN rss_feeds f ON r.feed_id = f.id
                """
                for idx, row in enumerate(cur.execute(sql), 1):
                    items.append({
                        "title": (row["title"] or "").strip(),
                        "platform_id": row["feed_id"],
                        "platform_name": "RSS:" + (row["feed_name"] or row["feed_id"]),
                        "rank": min(idx, 25),
                        "url": row["url"] or "",
                        "summary": (row["summary"] or "")[:240],
                        "published_at": row["published_at"] or "",
                        "crawl_count": int(row["crawl_count"] or 1),
                        "source_type": "rss",
                        "date": stem,
                    })
                conn.close()
            except Exception as exc:
                sys.stderr.write("[WARN] Failed reading RSS DB {}: {}\n".format(db_path, exc))

    return items


def fetch_url_text(url, timeout=12, retries=1):
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(1.0 * (attempt + 1))
    raise last_err


def fetch_live_platforms(api_url, platform_ids, strict_domain=True):
    """Fetch live hot lists from NewsNow API (same upstream used by TrendRadar)."""
    items = []
    today = datetime.date.today().isoformat()
    for pid in platform_ids:
        pname, expected_domain = DEFAULT_PLATFORMS.get(pid, (pid, ""))
        url = "{}?id={}&latest".format(api_url.rstrip("/"), urllib.parse.quote(pid))
        try:
            raw = fetch_url_text(url, timeout=12, retries=1)
            payload = json.loads(raw)
            rows = payload.get("items") or []
            if strict_domain and expected_domain:
                bad = [r for r in rows if r.get("url") and not check_domain_safety(r.get("url"), expected_domain)]
                if bad and len(bad) == len(rows):
                    sys.stderr.write("[WARN] Domain check failed for {}, skipping.\n".format(pid))
                    continue
            for rank, row in enumerate(rows, 1):
                title = (row.get("title") or "").strip()
                if not title:
                    continue
                items.append({
                    "title": title,
                    "platform_id": pid,
                    "platform_name": pname,
                    "rank": rank,
                    "url": row.get("url") or row.get("mobileUrl") or "",
                    "summary": "",
                    "published_at": "",
                    "crawl_count": 1,
                    "source_type": "platform",
                    "date": today,
                })
        except Exception as exc:
            sys.stderr.write("[WARN] Live fetch failed for {}: {}\n".format(pid, exc))
    return items


def compute_freshness_score(published_at, date_str, crawl_count):
    """Compute Freshness score (0-15 points)."""
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    if published_at:
        try:
            dt = datetime.datetime.fromisoformat(published_at.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            age_hours = max(0.0, (now_utc - dt).total_seconds() / 3600.0)
            if age_hours <= 12:
                return 15.0
            if age_hours <= 24:
                return 13.5
            if age_hours <= 48:
                return 11.0
            if age_hours <= 72:
                return 8.5
            if age_hours <= 168:
                return 5.0
            return 2.0
        except Exception:
            pass

    if date_str:
        try:
            d = datetime.date.fromisoformat(date_str[:10])
            age_days = max(0, (datetime.date.today() - d).days)
            if age_days == 0:
                return min(15.0, 12.0 + min(crawl_count, 3) * 1.0)
            if age_days == 1:
                return 10.0
            if age_days <= 3:
                return 6.5
            return 3.0
        except Exception:
            pass
    return 10.0


def cluster_and_score(items, keywords, exclude_keywords, penalty_keywords, penalty_points=12.0):
    """
    Cluster similar cross-platform titles and score each candidate topic:
      Practicality 40% + Relevance 27% + Popularity 18% + Freshness 15% - Penalty (12/hit)
    """
    kw_list = [k.strip().lower() for k in keywords if k.strip()]
    ex_list = [k.strip().lower() for k in exclude_keywords if k.strip()]
    pen_list = [k.strip().lower() for k in penalty_keywords if k.strip()]

    clusters = []
    for item in items:
        title = item["title"]
        if not title:
            continue
        low = title.lower()
        if any(ex in low for ex in ex_list):
            continue

        norm = normalize_title(title)
        toks = title_tokens(title)
        matched_cluster = None
        for cl in clusters:
            if norm == cl["norm"] or jaccard(toks, cl["tokens"]) >= 0.48:
                matched_cluster = cl
                break

        pid = item["platform_id"]
        stype = item.get("source_type", "platform")
        p_wt = platform_weight(pid, stype)

        if matched_cluster is None:
            clusters.append({
                "title": title,
                "norm": norm,
                "tokens": toks,
                "platforms": {pid: item["platform_name"]},
                "platform_weights": {pid: p_wt},
                "best_rank": item["rank"],
                "max_crawl_count": item.get("crawl_count", 1),
                "urls": [item["url"]] if item.get("url") else [],
                "variants": [title],
                "summaries": [item.get("summary", "")] if item.get("summary") else [],
                "source_types": {stype},
                "published_at": item.get("published_at", ""),
                "date": item.get("date", ""),
            })
        else:
            cl = matched_cluster
            cl["platforms"][pid] = item["platform_name"]
            cl["platform_weights"][pid] = p_wt
            cl["best_rank"] = min(cl["best_rank"], item["rank"])
            cl["max_crawl_count"] = max(cl["max_crawl_count"], item.get("crawl_count", 1))
            if item.get("url") and item["url"] not in cl["urls"]:
                cl["urls"].append(item["url"])
            if title not in cl["variants"]:
                cl["variants"].append(title)
            if item.get("summary"):
                cl["summaries"].append(item["summary"])
            cl["source_types"].add(stype)
            if item.get("published_at") and (not cl["published_at"] or item["published_at"] > cl["published_at"]):
                cl["published_at"] = item["published_at"]

    scored = []
    for cl in clusters:
        title_text = " ".join(cl["variants"]).lower()
        full_text = (title_text + " " + " ".join(cl["summaries"])).lower()

        max_p_weight = max(cl["platform_weights"].values()) if cl["platform_weights"] else 1.0
        avg_p_weight = sum(cl["platform_weights"].values()) / max(len(cl["platform_weights"]), 1)
        is_finance_only = all(pid in FINANCE_PLATFORMS for pid in cl["platforms"])
        has_boosted = any(w >= 1.15 for w in cl["platform_weights"].values())

        # 1. Practicality (0 - 40 points)
        strong_hits = [s for s in PRACTICAL_STRONG_SIGNALS if s in full_text]
        med_hits = [s for s in PRACTICAL_MEDIUM_SIGNALS if s in full_text]
        # Base source practicality affinity
        if is_finance_only:
            base_prac = 4.0
        elif has_boosted:
            base_prac = 14.0
        else:
            base_prac = 8.0
        prac_signal_pts = min(22.0, len(strong_hits) * 8.5 + len(med_hits) * 3.0)
        # Extra bonus for explicit how-to / hands-on question framing
        if any(w in title_text for w in ("如何", "怎么", "实测", "指南", "教程", "避坑", "上手", "配置", "开源", "工具", "how to", "guide")):
            prac_signal_pts += 4.0
        practicality = round(min(40.0, base_prac + prac_signal_pts), 1)

        # 2. Relevance (0 - 27 points)
        matched_kws = [k for k in kw_list if k in full_text]
        if kw_list:
            rel_raw = len(matched_kws) * 9.0 + (3.0 if any(k in title_text for k in kw_list) else 0.0)
        else:
            rel_raw = len(med_hits) * 5.0
        # Apply gentle platform relevance factor (finance-only slightly reduced, tech/Zhihu/Bilibili boosted)
        relevance = round(min(27.0, rel_raw * min(max_p_weight, 1.15)), 1)

        # 3. Popularity (0 - 18 points), weighted by platform multiplier
        p_count = len(cl["platforms"])
        rank = cl["best_rank"]
        if rank <= 3:
            rank_pts = 10.0
        elif rank <= 10:
            rank_pts = 8.0
        elif rank <= 20:
            rank_pts = 5.5
        else:
            rank_pts = 3.5
        resonance_pts = min(8.0, (p_count - 1) * 4.5 + min(cl["max_crawl_count"] - 1, 3) * 1.0)
        popularity = round(min(18.0, (rank_pts + resonance_pts) * avg_p_weight), 1)

        # 4. Freshness (0 - 15 points)
        freshness = round(compute_freshness_score(cl["published_at"], cl["date"], cl["max_crawl_count"]), 1)

        # 5. Non-practical penalty (-12 per hit)
        penalty_hits = [p for p in pen_list if p in title_text]
        penalty = round(len(penalty_hits) * penalty_points, 1)

        total = round(max(0.0, practicality + relevance + popularity + freshness - penalty), 1)
        hkr_tags = estimate_hkr(cl["title"], full_text, strong_hits, p_count, rank)
        angle = suggest_angle(cl["title"], matched_kws, strong_hits)

        scored.append({
            "score": total,
            "hkr": "+".join(hkr_tags) if hkr_tags else "-",
            "hkr_count": len(hkr_tags),
            "title": cl["title"],
            "platforms": list(cl["platforms"].values()),
            "platform_count": p_count,
            "best_rank": rank,
            "crawl_count": cl["max_crawl_count"],
            "matched_keywords": matched_kws,
            "penalty_hits": penalty_hits,
            "score_breakdown": {
                "practicality": practicality,
                "relevance": relevance,
                "popularity": popularity,
                "freshness": freshness,
                "penalty": -penalty if penalty > 0 else 0.0,
                "platform_weight": round(avg_p_weight, 2),
            },
            "suggested_angle": angle,
            "url": cl["urls"][0] if cl["urls"] else "",
            "published_at": cl["published_at"],
            "related_titles": cl["variants"][1:4],
        })

    scored.sort(key=lambda x: (-x["score"], -x["score_breakdown"]["practicality"], x["best_rank"]))
    return scored


def estimate_hkr(title, full_text, strong_hits, platform_count, best_rank):
    """Heuristic HKR (Happy / Knowledge / Resonance) pre-screening tags for Stage 1."""
    low = title.lower()
    tags = []
    # H (Happy / Curiosity / Suspense)
    if (
        any(w in low for w in ("？", "?", "为什么", "为何", "居然", "竟然", "揭秘", "实测", "对比", "vs", "开源", "首发", "新版本", "玩法", "技巧", "神奇", "意外"))
        or best_rank <= 5
    ):
        tags.append("H")
    # K (Knowledge / Actionable value)
    if strong_hits or any(w in full_text for w in ("指南", "教程", "配置", "原理", "架构", "代码", "文档", "api", "prompt", "排查")):
        tags.append("K")
    # R (Resonance / Shared pain point or multi-platform buzz)
    if (
        platform_count >= 2
        or any(w in low for w in ("卡顿", "报错", "崩了", "踩坑", "避坑", "平替", "免费", "收费", "省钱", "省时", "便宜", "涨价", "限流", "效率", "打工人", "程序员", "焦虑", "替代"))
    ):
        tags.append("R")
    return tags


def suggest_angle(title, matched_kws, strong_hits):
    low = title.lower()
    if any(w in low for w in ("对比", "vs", "评测", "跑分", "超越", "横评", "benchmark")):
        return "对比实测型（逐一展示 + 升番排序 + 同题耗时/效果表）"
    if any(w in low for w in ("卡顿", "报错", "崩了", "漏洞", "故障", "翻车", "限流", "收费", "封号")):
        return "痛点排雷 / 调查实验型（亲自排查叙事 + 层层发现 + 可复制解法）"
    if any(w in low for w in ("避坑", "心得", "总结", "经验", "工作流", "方法", "习惯", "架构", "复盘")):
        return "避坑拆解 / 方法论型（谦逊铺垫 + 坦诚学习成本 + 今日可执行动作）"
    if any(w in low for w in ("开源", "github", "发布", "更新", "上线", "新版本", "模型", "agent", "mcp", "cli", "插件", "release", "introducing")) or strong_hits or matched_kws:
        return "上手实操型（痛点导读 + 分步配置/提示词 + 能动与别动边界）"
    return "痛点排雷 / 调查实验型（剥离情绪，亲自验证对读者的实际影响与动作）"


def format_markdown(topics, mode_label, total_raw, rss_status=None):
    lines = [
        "# TrendRadar 选题候选池（实用性优先权重）",
        "",
        "- 数据模式：{}".format(mode_label),
        "- 评分权重：实用 40% / 相关性 27% / 热度 18% / 时效 15%（知乎/B站/科技RSS加权，财经平台降权；惩罚词每命中 -12 分）",
        "- 生成时间：{}".format(datetime.datetime.now().strftime("%Y-%m-%d %H:%M")),
        "- 原始条目：{} 条，聚合后输出 Top {}".format(total_raw, len(topics)),
    ]
    if rss_status:
        ok_cnt = sum(1 for v in rss_status.values() if v.get("status") == "ok")
        skip_names = [v["name"] for v in rss_status.values() if v.get("status") != "ok"]
        rss_note = "- RSS 状态：成功 {}/{} 源".format(ok_cnt, len(rss_status))
        if skip_names:
            rss_note += "（已自动跳过失败源：{}）".format("、".join(skip_names))
        lines.append(rss_note)

    lines.extend([
        "",
        "| # | 总分 | HKR | 实用/相关/热度/时效 | 扣分 | 热点标题 | 来源平台 | 推荐原型与切入角 |",
        "|---:|---:|:---:|---|---:|---|---|---|",
    ])
    for idx, t in enumerate(topics, 1):
        sb = t["score_breakdown"]
        bd_str = "{}/{}/{}/{}".format(sb["practicality"], sb["relevance"], sb["popularity"], sb["freshness"])
        pen_str = "-{} ({})".format(int(abs(sb["penalty"])), ",".join(t["penalty_hits"])) if t["penalty_hits"] else "0"
        title_cell = t["title"].replace("|", "｜")
        if t["url"]:
            title_cell = "[{}]({})".format(title_cell, t["url"])
        plats = " / ".join(t["platforms"][:3])
        if len(t["platforms"]) > 3:
            plats += " +{}".format(len(t["platforms"]) - 3)
        lines.append("| {} | **{}** | `{}` | {} | {} | {} | {} | {} |".format(
            idx, t["score"], t.get("hkr", "-"), bd_str, pen_str, title_cell, plats, t["suggested_angle"]
        ))
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description="Fetch & score TrendRadar topics (practicality-first).")
    ap.add_argument("--db-dir", default="", help="Path to local TrendRadar output directory (containing news/ and rss/ SQLite DBs)")
    ap.add_argument("--days", type=int, default=2, help="Lookback days for local SQLite mode (default: 2)")
    ap.add_argument("--live", action="store_true", help="Fetch live hot topics from TrendRadar upstream NewsNow API")
    ap.add_argument("--api-url", default=DEFAULT_API_URL, help="NewsNow API URL (default: TrendRadar upstream)")
    ap.add_argument("--platforms", default="zhihu,bilibili-hot-search,weibo,toutiao,baidu,wallstreetcn-hot,cls-hot",
                    help="Comma-separated platform IDs")
    ap.add_argument("--rss", action="store_true", help="Include tech RSS feeds via scripts/fetch_rss.py (max 25/feed, fault-tolerant)")
    ap.add_argument("--max-rss-per-feed", type=int, default=25, help="Max items per RSS feed (default: 25)")
    ap.add_argument("--keywords", default="", help="Comma-separated target domain keywords for relevance scoring")
    ap.add_argument("--only-matched", action="store_true", help="Only keep topics matching at least one keyword")
    ap.add_argument("--exclude", default="明星,恋情,绯闻,离婚,出轨,综艺", help="Comma-separated hard-excluded noise keywords")
    ap.add_argument("--penalty-keywords", default=",".join(DEFAULT_PENALTY_KEYWORDS),
                    help="Comma-separated non-practical penalty keywords (-12 pts each)")
    ap.add_argument("--penalty-points", type=float, default=12.0, help="Points deducted per penalty keyword hit (default: 12)")
    ap.add_argument("--top", type=int, default=15, help="Number of top topics to output (default: 15)")
    ap.add_argument("--output", default="", help="Write JSON output to file")
    ap.add_argument("--md-output", default="", help="Write Markdown table output to file")
    args = ap.parse_args()

    if not args.db_dir and not args.live:
        ap.error("Specify either --db-dir <TrendRadar/output> or --live")

    platform_ids = [p.strip() for p in args.platforms.split(",") if p.strip()]
    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    excludes = [k.strip() for k in args.exclude.split(",") if k.strip()]
    penalties = [k.strip() for k in args.penalty_keywords.split(",") if k.strip()]

    raw_items = []
    mode_parts = []
    rss_status = None

    if args.db_dir:
        mode_parts.append("本地 TrendRadar SQLite ({})".format(args.db_dir))
        raw_items.extend(fetch_from_local_db(
            args.db_dir, days=args.days,
            platforms_filter=set(platform_ids) if args.platforms else None,
            include_rss=True,
        ))
    if args.live:
        mode_parts.append("实时抓取 (NewsNow{})".format(" + 科技RSS" if args.rss else ""))
        raw_items.extend(fetch_live_platforms(args.api_url, platform_ids))
        if args.rss:
            if fetch_all_rss is not None:
                rss_items, rss_status = fetch_all_rss(max_per_feed=args.max_rss_per_feed)
                raw_items.extend(rss_items)
            else:
                sys.stderr.write("[WARN] scripts/fetch_rss.py not found; skipping live RSS.\n")

    scored = cluster_and_score(raw_items, keywords, excludes, penalties, penalty_points=args.penalty_points)
    if args.only_matched and keywords:
        scored = [t for t in scored if t["matched_keywords"]]

    top_topics = scored[:args.top]
    md = format_markdown(top_topics, " + ".join(mode_parts), len(raw_items), rss_status=rss_status)

    if args.output:
        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump({
                "generated_at": datetime.datetime.now().isoformat(),
                "mode": " + ".join(mode_parts),
                "weights": {"practicality": 40, "relevance": 27, "popularity": 18, "freshness": 15, "penalty_per_hit": args.penalty_points},
                "penalty_keywords": penalties,
                "rss_status": rss_status,
                "total_raw": len(raw_items),
                "topics": top_topics,
            }, f, ensure_ascii=False, indent=2)
        sys.stderr.write("[OK] Wrote JSON: {} ({} topics)\n".format(args.output, len(top_topics)))

    if args.md_output:
        os.makedirs(os.path.dirname(os.path.abspath(args.md_output)), exist_ok=True)
        with open(args.md_output, "w", encoding="utf-8") as f:
            f.write(md)
        sys.stderr.write("[OK] Wrote Markdown: {}\n".format(args.md_output))

    sys.stdout.write(md)


if __name__ == "__main__":
    main()
