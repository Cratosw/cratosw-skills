#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fetch tech & AI RSS/Atom feeds with per-feed cap (default 25) and fault tolerance
(single feed failure automatically skips without aborting the batch).

Self-contained inside the wechat-content-pipeline skill (Python stdlib only).

Built-in feeds:
  - 量子位 (qbitai)
  - InfoQ中文 (infoq-cn)
  - 少数派 (sspai)
  - TechCrunch AI (techcrunch-ai)
  - OpenAI News (openai-news)
  - Hacker News (hacker-news)
  - 阮一峰的网络日志 (ruanyifeng)

Usage:
  python scripts/fetch_rss.py --max-per-feed 25 --output rss_items.json
"""

import argparse
import datetime
import email.utils
import html
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

# Force UTF-8 console output so Chinese never crashes on GBK (Windows) or ASCII (LANG=C) terminals
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

TECH_RSS_FEEDS = [
    ("qbitai", "量子位", "https://www.qbitai.com/feed"),
    ("infoq-cn", "InfoQ中文", "https://www.infoq.cn/feed"),
    ("sspai", "少数派", "https://sspai.com/feed"),
    ("techcrunch-ai", "TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("openai-news", "OpenAI News", "https://openai.com/news/rss.xml"),
    ("hacker-news", "Hacker News", "https://hnrss.org/frontpage"),
    ("ruanyifeng", "阮一峰的网络日志", "https://www.ruanyifeng.com/blog/atom.xml"),
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

ATOM_NS = "{http://www.w3.org/2005/Atom}"


def _clean_text(raw):
    if not raw:
        return ""
    txt = re.sub(r"<[^>]+>", " ", raw)
    txt = html.unescape(txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _parse_datetime(raw):
    """Parse RFC 2822 or ISO 8601 date string into ISO-8601 UTC string."""
    if not raw:
        return ""
    s = raw.strip()
    try:
        dt = email.utils.parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc).isoformat()
    except Exception:
        pass
    try:
        iso = s.replace("Z", "+00:00")
        dt = datetime.datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc).isoformat()
    except Exception:
        return ""


def _fetch_xml(url, timeout=12, retries=1):
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(1.0)
    raise last_err


def fetch_single_feed(feed_id, feed_name, feed_url, max_items=25, timeout=12):
    """Fetch and parse one RSS/Atom feed, returning at most max_items entries."""
    raw = _fetch_xml(feed_url, timeout=timeout, retries=1)
    root = ET.fromstring(raw)

    entries = root.findall(".//item")
    is_atom = False
    if not entries:
        entries = root.findall(".//{}entry".format(ATOM_NS))
        is_atom = True

    today = datetime.date.today().isoformat()
    items = []
    for rank, entry in enumerate(entries[:max_items], 1):
        if is_atom:
            title_el = entry.find("{}title".format(ATOM_NS))
            link_el = entry.find("{}link".format(ATOM_NS))
            pub_el = entry.find("{}published".format(ATOM_NS))
            if pub_el is None:
                pub_el = entry.find("{}updated".format(ATOM_NS))
            sum_el = entry.find("{}summary".format(ATOM_NS))
            if sum_el is None:
                sum_el = entry.find("{}content".format(ATOM_NS))
        else:
            title_el = entry.find("title")
            link_el = entry.find("link")
            pub_el = entry.find("pubDate")
            sum_el = entry.find("description")

        title = _clean_text(title_el.text if title_el is not None else "")
        link = ""
        if link_el is not None:
            link = (link_el.text or "").strip() or link_el.attrib.get("href", "").strip()
        pub_iso = _parse_datetime(pub_el.text if pub_el is not None else "")
        summary = _clean_text(sum_el.text if sum_el is not None else "")[:240]

        if not title:
            continue

        items.append({
            "title": title,
            "platform_id": feed_id,
            "platform_name": "RSS:" + feed_name,
            "rank": rank,
            "url": link,
            "summary": summary,
            "published_at": pub_iso,
            "crawl_count": 1,
            "source_type": "rss",
            "date": pub_iso[:10] if pub_iso else today,
        })

    return items


def fetch_all_rss(feeds=None, max_per_feed=25, timeout=12):
    """Fetch all configured RSS feeds; skip any failing feed automatically."""
    feed_list = feeds if feeds is not None else TECH_RSS_FEEDS
    all_items = []
    status = {}
    for fid, fname, furl in feed_list:
        try:
            entries = fetch_single_feed(fid, fname, furl, max_items=max_per_feed, timeout=timeout)
            all_items.extend(entries)
            status[fid] = {"name": fname, "status": "ok", "count": len(entries)}
        except Exception as exc:
            status[fid] = {"name": fname, "status": "skipped", "error": str(exc)}
            sys.stderr.write("[WARN] RSS feed skipped ({} / {}): {}\n".format(fid, fname, exc))
    return all_items, status


def main():
    ap = argparse.ArgumentParser(description="Fetch tech RSS feeds (max 25/feed, fault-tolerant).")
    ap.add_argument("--feeds", default="", help="Comma-separated feed IDs to fetch (default: all built-in tech feeds)")
    ap.add_argument("--max-per-feed", type=int, default=25, help="Max items per RSS feed (default: 25)")
    ap.add_argument("--timeout", type=int, default=12, help="Per-feed HTTP timeout in seconds (default: 12)")
    ap.add_argument("--output", default="", help="Optional JSON output file path")
    args = ap.parse_args()

    selected = TECH_RSS_FEEDS
    if args.feeds.strip():
        wanted = {x.strip() for x in args.feeds.split(",") if x.strip()}
        selected = [f for f in TECH_RSS_FEEDS if f[0] in wanted]

    items, status = fetch_all_rss(feeds=selected, max_per_feed=args.max_per_feed, timeout=args.timeout)
    payload = {
        "generated_at": datetime.datetime.now().isoformat(),
        "total_items": len(items),
        "feed_status": status,
        "items": items,
    }

    if args.output:
        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        sys.stderr.write("[OK] Wrote {} ({} items from {} feeds)\n".format(args.output, len(items), len(status)))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
