#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Optional personal corpus calibrator for wechat-content-pipeline.
Analyzes 1..N historical articles (.md, .txt, or .html) written by the user to extract
personal rhythm metrics (sentence length, paragraph pacing, single-line breaks, heading
density, question cadence, signature transitions) and outputs a JSON profile compatible
with `check_ai_taste.py --profile <style-profile.json>`.

Python 3.8+ standard library only.

Usage:
  python scripts/calibrate_style_profile.py --inputs post1.md post2.md --output style-profile.json
  python scripts/calibrate_style_profile.py --dir ./my-articles --output style-profile.json --md-output style-profile.md
"""

import argparse
import datetime
import glob
import html
import json
import math
import os
import re
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

EVIDENCE_PATTERNS = [
    r"\d+(?:\.\d+)?\s*(?:GB|MB|KB|TB|%|ms|s|秒|分钟|小时|天|行|个|次|元|美元|倍)",
    r"(?:~\/|[A-Za-z]:\\|\/[a-zA-Z0-9_\-\.]+){1,}",
    r"v\d+\.\d+(?:\.\d+)?",
    r"`[^`]{2,40}`",
    r"https?://[^\s\)\"']+",
]

CANDIDATE_TRANSITIONS = [
    "简单说", "先说结论", "坦率讲", "坦率的讲", "说实话", "说真的", "老实说",
    "顺便说一句", "顺着说", "回到", "换个角度", "不过", "另外", "其实",
    "光说不练假把式", "好消息是", "坏消息是", "丑话说在前面", "重点来了",
    "这也是为什么", "我自己的感受是", "实测下来", "踩过的坑", "总结一句话",
]

DEFAULT_HIGH_RISK = [
    "说白了", "这意味着", "意味着什么", "本质上", "换句话说", "不难发现", "总的来说",
]


def _percentile(sorted_vals, pct):
    if not sorted_vals:
        return 0
    idx = int(round((len(sorted_vals) - 1) * pct))
    idx = max(0, min(len(sorted_vals) - 1, idx))
    return sorted_vals[idx]


def _std(vals):
    if len(vals) < 2:
        return 0.0
    mean = sum(vals) / float(len(vals))
    return math.sqrt(sum((x - mean) ** 2 for x in vals) / float(len(vals)))


def extract_article_structure(path):
    """Extract clean paragraphs, headings count, and bold count from .md/.txt/.html."""
    ext = os.path.splitext(path)[1].lower()
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        raw = f.read()

    if ext in (".html", ".htm"):
        # Prefer #js_content if exported from WeChat HTML
        m = re.search(r'<div[^>]+id=["\']js_content["\'][^>]*>(.*?)</div>\s*</div>', raw, flags=re.DOTALL | re.IGNORECASE)
        body = m.group(1) if m else raw
        body = re.sub(r"<(script|style|pre)\b[^>]*>.*?</\1>", " ", body, flags=re.DOTALL | re.IGNORECASE)
        headings = len(re.findall(r"<(h2|h3|section)\b[^>]*border-left", body, flags=re.IGNORECASE))
        bolds = len(re.findall(r"<(strong|b)\b", body, flags=re.IGNORECASE))
        # Split into paragraphs by block tags
        raw_blocks = re.split(r"</(?:p|section|blockquote|li|tr|h1|h2|h3)>", body, flags=re.IGNORECASE)
        paragraphs = []
        for blk in raw_blocks:
            txt = html.unescape(re.sub(r"<[^>]+>", "", blk)).strip()
            if txt and len(re.findall(r"[\u4e00-\u9fff]", txt)) >= 2:
                paragraphs.append(txt)
        return {"paragraphs": paragraphs, "headings": headings, "bolds": bolds}

    # Markdown / plain text
    lines = raw.splitlines()
    start_idx = 0
    if lines and lines[0].strip() == "---":
        for idx in range(1, len(lines)):
            if lines[idx].strip() == "---":
                start_idx = idx + 1
                break

    paragraphs = []
    headings = 0
    bolds = 0
    in_code = False
    buf = []

    def flush_buf():
        if buf:
            joined = " ".join(buf).strip()
            if joined:
                paragraphs.append(joined)
            buf.clear()

    for line in lines[start_idx:]:
        s = line.strip()
        if s.startswith("```"):
            flush_buf()
            in_code = not in_code
            continue
        if in_code:
            continue
        if not s:
            flush_buf()
            continue
        if s in ("---", "***", "___"):
            flush_buf()
            continue
        if s.startswith("# "):
            flush_buf()
            continue
        if s.startswith(("## ", "### ")):
            flush_buf()
            headings += 1
            continue
        if s.startswith("|"):
            flush_buf()
            continue
        bolds += len(re.findall(r"\*\*(.+?)\*\*", s))
        clean_s = re.sub(r"^>\s*", "", s)
        clean_s = re.sub(r"^([-*+]|\d+\.)\s+", "", clean_s)
        buf.append(clean_s)
    flush_buf()
    return {"paragraphs": paragraphs, "headings": headings, "bolds": bolds}


def calibrate(paths, allow_words=None, extra_ban_words=None):
    sentence_lengths = []
    para_lengths = []
    single_sentence_paras = 0
    total_paras = 0
    total_cn_chars = 0
    total_headings = 0
    total_bolds = 0
    total_evidence = 0
    total_questions = 0
    transition_counts = {}
    habitual_default_bans = {}

    for p in paths:
        parsed = extract_article_structure(p)
        total_headings += parsed["headings"]
        total_bolds += parsed["bolds"]

        for para in parsed["paragraphs"]:
            cn_para = len(re.findall(r"[\u4e00-\u9fff]", para))
            if cn_para == 0:
                continue
            total_paras += 1
            total_cn_chars += cn_para
            para_lengths.append(cn_para)
            total_questions += len(re.findall(r"[？?]", para))

            for pat in EVIDENCE_PATTERNS:
                total_evidence += len(re.findall(pat, para))

            for tr in CANDIDATE_TRANSITIONS:
                cnt = para.count(tr)
                if cnt:
                    transition_counts[tr] = transition_counts.get(tr, 0) + cnt

            for dw in DEFAULT_HIGH_RISK:
                cnt = para.count(dw)
                if cnt:
                    habitual_default_bans[dw] = habitual_default_bans.get(dw, 0) + cnt

            segs = [seg.strip() for seg in re.split(r"[。！？!?；;\n]", para) if seg.strip()]
            cn_segs = [len(re.findall(r"[\u4e00-\u9fff]", seg)) for seg in segs]
            cn_segs = [x for x in cn_segs if x >= 2]
            if len(cn_segs) == 1:
                single_sentence_paras += 1
            sentence_lengths.extend(cn_segs)

    sentence_lengths.sort()
    para_lengths.sort()
    k_factor = max(total_cn_chars / 1000.0, 0.3)

    avg_sent = round(sum(sentence_lengths) / max(len(sentence_lengths), 1), 1)
    med_sent = _percentile(sentence_lengths, 0.50)
    p90_sent = _percentile(sentence_lengths, 0.90)
    sent_std = round(_std(sentence_lengths), 1)

    avg_para = round(sum(para_lengths) / max(len(para_lengths), 1), 1)
    para_std = round(_std(para_lengths), 1)
    single_para_ratio = round(single_sentence_paras / max(total_paras, 1), 2)
    headings_per_k = round(total_headings / k_factor, 1)
    bold_per_k = round(total_bolds / k_factor, 1)
    evidence_per_k = round(total_evidence / k_factor, 1)
    questions_per_k = round(total_questions / k_factor, 1)

    # Derive personalized check_ai_taste thresholds within sensible guardrails
    rec_max_sent = max(36, min(62, int(round(p90_sent * 1.15)) if p90_sent else 48))
    rec_min_evidence = round(max(4.0, min(12.0, evidence_per_k * 0.75 if evidence_per_k else 6.0)), 1)
    rec_max_bold = round(max(12.0, min(35.0, max(bold_per_k * 1.5, 18.0))), 1)

    if headings_per_k < 0.8:
        structure_style = "无小标题一气呵成派（靠口语转场与短段推进）"
    elif headings_per_k <= 3.2:
        structure_style = "轻量分节实战派（大板块小标题 + 短段落）"
    else:
        structure_style = "高密清单手册派（多级小标题 + 步骤拆解）"

    top_transitions = [
        {"phrase": k, "count": v}
        for k, v in sorted(transition_counts.items(), key=lambda x: (-x[1], x[0]))[:10]
    ]
    frequent_habitual_words = [
        k for k, v in sorted(habitual_default_bans.items(), key=lambda x: -x[1])
        if v >= max(2, len(paths))
    ]

    final_allow = sorted(set(allow_words or []))
    final_ban = sorted(set(extra_ban_words or []))

    return {
        "generated_at": datetime.datetime.now().isoformat(),
        "sample_count": len(paths),
        "samples": [os.path.basename(p) for p in paths],
        "total_cn_chars": total_cn_chars,
        "metrics": {
            "avg_sentence_cn_chars": avg_sent,
            "median_sentence_cn_chars": med_sent,
            "p90_sentence_cn_chars": p90_sent,
            "sentence_len_std": sent_std,
            "avg_paragraph_cn_chars": avg_para,
            "para_len_std": para_std,
            "single_sentence_para_ratio": single_para_ratio,
            "headings_per_1000_chars": headings_per_k,
            "bold_per_1000_chars": bold_per_k,
            "evidence_per_1000_chars": evidence_per_k,
            "questions_per_1000_chars": questions_per_k,
            "structure_style": structure_style,
        },
        "signature_transitions": top_transitions,
        "habitual_words_notice": frequent_habitual_words,
        "lint_thresholds": {
            "max_sentence_cn_chars": rec_max_sent,
            "min_evidence_per_1000_chars": rec_min_evidence,
            "max_bold_per_1000_chars": rec_max_bold,
            "allow_words": final_allow,
            "extra_ban_words": final_ban,
        },
    }


def format_profile_markdown(profile):
    m = profile["metrics"]
    lt = profile["lint_thresholds"]
    trs = "、".join("「{}」({})".format(t["phrase"], t["count"]) for t in profile["signature_transitions"]) or "（样本较少，未检出显著高频词）"
    lines = [
        "# 个人历史语料风格校准卡",
        "",
        "- 样本篇数：{} 篇（共 {} 汉字）".format(profile["sample_count"], profile["total_cn_chars"]),
        "- 结构偏好：**{}**（小标题 {}/千字）".format(m["structure_style"], m["headings_per_1000_chars"]),
        "- 句长节奏：平均 **{}** 字 / 中位数 **{}** 字 / P90 **{}** 字 / 标准差 **{}**".format(
            m["avg_sentence_cn_chars"], m["median_sentence_cn_chars"], m["p90_sentence_cn_chars"], m.get("sentence_len_std", 0)
        ),
        "- 段落呼吸感：平均每段 **{}** 字（标准差 **{}**），单句独立成段占比 **{}%**".format(
            m["avg_paragraph_cn_chars"], m.get("para_len_std", 0), int(round(m["single_sentence_para_ratio"] * 100))
        ),
        "- 扫读与互动：加粗锚点 **{}/千字** · 硬细节 **{}/千字** · 疑问句 **{}/千字**".format(
            m["bold_per_1000_chars"], m["evidence_per_1000_chars"], m["questions_per_1000_chars"]
        ),
        "- 高频个人转场词：{}".format(trs),
        "",
        "## 联动 `check_ai_taste.py --profile` 校准阈值",
        "",
        "- 长难句预警阈值：`>{} 汉字`".format(lt["max_sentence_cn_chars"]),
        "- 最低硬细节密度：`≥{}/千字`".format(lt["min_evidence_per_1000_chars"]),
        "- 最高加粗锚点密度：`≤{}/千字`".format(lt["max_bold_per_1000_chars"]),
    ]
    if profile["habitual_words_notice"]:
        lines.append(
            "- 提示：你在历史文章中高频使用了默认黑名单词 `{}`；若确属个人口癖，可在校准时加 `--allow-words \"{}\"` 豁免。".format(
                "、".join(profile["habitual_words_notice"]), ",".join(profile["habitual_words_notice"])
            )
        )
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description="Calibrate personal writing rhythm & anti-AI thresholds from past articles.")
    ap.add_argument("--inputs", nargs="*", default=[], help="Paths to historical .md / .txt / .html articles")
    ap.add_argument("--dir", default="", help="Directory containing historical .md / .txt / .html articles")
    ap.add_argument("--allow-words", default="", help="Comma-separated personal habitual words to exempt from high-risk cliche ban")
    ap.add_argument("--extra-ban-words", default="", help="Comma-separated extra words you personally dislike and want banned")
    ap.add_argument("--output", required=True, help="Output JSON profile path (for check_ai_taste.py --profile)")
    ap.add_argument("--md-output", default="", help="Optional Markdown summary card path")
    args = ap.parse_args()

    paths = list(args.inputs)
    if args.dir:
        for ext in ("*.md", "*.txt", "*.html", "*.htm"):
            paths.extend(sorted(glob.glob(os.path.join(args.dir, ext))))
    paths = [p for p in paths if os.path.isfile(p)]
    if not paths:
        ap.error("Provide at least one existing article file via --inputs or --dir")

    allow_w = [w.strip() for w in args.allow_words.split(",") if w.strip()]
    ban_w = [w.strip() for w in args.extra_ban_words.split(",") if w.strip()]
    profile = calibrate(paths, allow_words=allow_w, extra_ban_words=ban_w)

    out_abs = os.path.abspath(args.output)
    os.makedirs(os.path.dirname(out_abs), exist_ok=True)
    with open(out_abs, "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)

    md_summary = format_profile_markdown(profile)
    if args.md_output:
        md_abs = os.path.abspath(args.md_output)
        os.makedirs(os.path.dirname(md_abs), exist_ok=True)
        with open(md_abs, "w", encoding="utf-8") as f:
            f.write(md_summary)

    sys.stdout.write(md_summary)
    sys.stderr.write("[OK] Wrote style profile: {} ({} samples)\n".format(args.output, len(paths)))


if __name__ == "__main__":
    main()
