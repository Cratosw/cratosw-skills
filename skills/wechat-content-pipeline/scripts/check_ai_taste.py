#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Static AI-taste detector & style linter for Chinese WeChat articles.
Checks Markdown (.md) or article spec JSON (.json) against anti-AI rules
and Cratosw's practical writing DNA.

Usage:
  python check_ai_taste.py --input draft.md
  python check_ai_taste.py --input spec.json --json
"""

import argparse
import json
import os
import re
import sys

# Force UTF-8 console output so emoji/Chinese never crash on GBK (Windows) or ASCII (LANG=C) terminals
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HIGH_RISK_CLICHES = [
    "赋能", "抓手", "闭环生态", "范式转移", "降维打击", "底层逻辑",
    "值得一提的是", "不可否认", "毫无疑问", "显而易见", "总而言之",
    "综上所述", "归根结底", "换言之", "众所周知", "话不多说",
    "让我们一起", "今天我们就来深入探讨", "随着人工智能的飞速发展",
    "随着技术的不断发展", "在这个信息爆炸的时代", "在这个快节奏的时代",
    "史无前例", "颠覆性", "革命性", "令人惊叹", "重塑", "全方位",
]

MEDIUM_RISK_PATTERNS = [
    ("空洞副词", r"(极大地|显著地|深度地|无缝地|高效地|全面地|充分地|有力地)"),
    ("机械过渡", r"(与此同时|不仅如此|除此之外|更进一步地说|由此可见|基于以上分析)"),
    ("公文/汇报腔", r"(旨在|致力于|依托于|聚焦于|助力|凸显|彰显|践行|落地生根)"),
    ("强行升华结尾", r"(未来已来|拥抱变化|拥抱AI|期待在评论区|欢迎点赞转发收藏|星辰大海|开启新篇章)"),
    ("套路排比句", r"不是[^。！？\n]{2,20}而是[^。！？\n]{2,25}"),
]

EVIDENCE_PATTERNS = [
    r"\d+(?:\.\d+)?\s*(?:GB|MB|KB|TB|%|ms|s|秒|分钟|小时|天|行|个|次|元|美元|倍)",
    r"(?:~\/|[A-Za-z]:\\|\/[a-zA-Z0-9_\-\.]+){1,}",
    r"v\d+\.\d+(?:\.\d+)?",
    r"`[^`]{2,40}`",
    r"https?://[^\s\)\"']+",
]


def load_text_lines(path):
    ext = os.path.splitext(path)[1].lower()
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read()

    if ext == ".json":
        spec = json.loads(raw)
        lines = []
        if spec.get("title"):
            lines.append(("title", spec["title"]))
        if spec.get("lead"):
            lines.append(("lead", spec["lead"]))
        for s_idx, sec in enumerate(spec.get("sections", []), 1):
            lines.append((f"section[{s_idx}].heading", sec.get("heading", "")))
            for b_idx, blk in enumerate(sec.get("blocks", []), 1):
                if blk.get("t") in ("code", "img", "prompt"):
                    continue
                txt = blk.get("text", "")
                if isinstance(blk.get("items"), list):
                    txt = " ".join(str(x) for x in blk["items"])
                if txt:
                    lines.append((f"section[{s_idx}].block[{b_idx}]", txt))
        return lines

    # Markdown: skip fenced code blocks
    lines = []
    in_code = False
    for idx, line in enumerate(raw.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not stripped:
            continue
        lines.append((f"L{idx}", stripped))
    return lines


def analyze(lines):
    high_hits = []
    med_hits = []
    long_sentences = []
    sequence_markers = 0
    contrast_count = 0
    total_cn_chars = 0
    evidence_count = 0
    bold_segments = 0

    for loc, text in lines:
        total_cn_chars += len(re.findall(r"[\u4e00-\u9fff]", text))
        bold_segments += len(re.findall(r"\*\*[^*]+\*\*", text))

        for pat in EVIDENCE_PATTERNS:
            evidence_count += len(re.findall(pat, text))

        if re.search(r"^(?:首先|其次|再次|最后)[，,：:]", text):
            sequence_markers += 1

        for word in HIGH_RISK_CLICHES:
            if word in text:
                high_hits.append({"loc": loc, "word": word, "snippet": text[:60]})

        for label, pat in MEDIUM_RISK_PATTERNS:
            for m in re.finditer(pat, text):
                if label == "套路排比句":
                    contrast_count += 1
                    if contrast_count <= 1:
                        continue  # Allow 1 strong contrast per article
                med_hits.append({"loc": loc, "type": label, "match": m.group(0), "snippet": text[:60]})

        # Check overly long Chinese sentences (>48 chars without punctuation break)
        if not text.startswith(("📝", "```", "|")):
            for seg in re.split(r"[。！？!?；;\n]", text):
                cn_len = len(re.findall(r"[\u4e00-\u9fff]", seg))
                if cn_len > 48:
                    long_sentences.append({"loc": loc, "cn_len": cn_len, "snippet": seg[:55] + "…"})

    # Compute AI-taste score (0 = natural human, 100 = heavy AI)
    score = 0
    score += len(high_hits) * 12
    score += len(med_hits) * 5
    if sequence_markers >= 3:
        score += 12
    score += min(15, len(long_sentences) * 3)

    evidence_per_k = round(evidence_count / max(total_cn_chars / 1000.0, 0.3), 1)
    if total_cn_chars >= 400 and evidence_per_k < 6.0:
        score += 10

    score = min(100, score)
    passed = (score <= 20) and (len(high_hits) == 0)

    return {
        "passed": passed,
        "ai_taste_score": score,
        "total_cn_chars": total_cn_chars,
        "evidence_count": evidence_count,
        "evidence_per_1000_chars": evidence_per_k,
        "bold_segments": bold_segments,
        "sequence_markers": sequence_markers,
        "high_risk_hits": high_hits,
        "medium_risk_hits": med_hits,
        "long_sentences": long_sentences,
    }


def print_report(result, path):
    status = "PASS ✅" if result["passed"] else "NEEDS POLISH ⚠️"
    print("=== 去 AI 化体检报告：{} ===".format(os.path.basename(path)))
    print("判定：{}  |  AI 味评分：{}/100（≤20 且高危词为 0 放行）".format(status, result["ai_taste_score"]))
    print("中文字数：{}  |  硬细节数：{}（{}/千字，建议 ≥6）  |  加粗锚点：{} 处".format(
        result["total_cn_chars"], result["evidence_count"], result["evidence_per_1000_chars"], result["bold_segments"]
    ))

    if result["high_risk_hits"]:
        print("\n[高危 AI 词命中（必须清除）]")
        for h in result["high_risk_hits"]:
            print("  - {} 命中「{}」: {}".format(h["loc"], h["word"], h["snippet"]))

    if result["medium_risk_hits"]:
        print("\n[中危 AI 味表达（建议改写）]")
        for m in result["medium_risk_hits"]:
            print("  - {} [{}]「{}」: {}".format(m["loc"], m["type"], m["match"], m["snippet"]))

    if result["sequence_markers"] >= 3:
        print("\n[结构警告] 检测到 {} 处「首先/其次/再次/最后」机械排比，建议改为步骤或 ①②③ 编号。".format(
            result["sequence_markers"]
        ))

    if result["long_sentences"]:
        print("\n[长难句预警（单句 >48 汉字，建议拆短句）]")
        for ls in result["long_sentences"][:8]:
            print("  - {} ({}字): {}".format(ls["loc"], ls["cn_len"], ls["snippet"]))

    if result["total_cn_chars"] >= 400 and result["evidence_per_1000_chars"] < 6.0:
        print("\n[细节密度偏低] 建议补充具体版本号、命令、文件路径或实测数值（无真实数据时明确留占位提示用户补充）。")


def main():
    ap = argparse.ArgumentParser(description="Check Chinese WeChat article draft for AI-sounding cliches.")
    ap.add_argument("--input", required=True, help="Path to draft .md or spec .json")
    ap.add_argument("--json", action="store_true", help="Output JSON report")
    ap.add_argument("--no-fail", action="store_true", help="Always exit 0 even when draft needs polish")
    args = ap.parse_args()

    lines = load_text_lines(args.input)
    result = analyze(lines)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_report(result, args.input)

    if not result["passed"] and not args.no_fail:
        sys.exit(2)


if __name__ == "__main__":
    main()
