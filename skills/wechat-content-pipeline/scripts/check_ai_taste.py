#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Evidence & distribution-aware AI-taste detector for Chinese WeChat articles (v1.4.2).
Goes beyond cliche wordlists to check:
  P0: First-hand vs second-hand vs format-only evidence grading (prints matched first-hand
      snippets for human verification against the material checklist), placeholder gate (>1 fails),
      and mode-aware attribution vs independent-judgment checks.
  P1: Sentence & paragraph length distribution (std/CV + single-sentence para ratio),
      pipeline component density including tables (max 2 kinds), profile-aware colloquial-kit
      rotation diversity, and content-assisted archetype structure-sequence matching.

Python 3.8+ standard library only.

Usage:
  python check_ai_taste.py --input draft.md
  python check_ai_taste.py --input draft.md --mode digest
  python check_ai_taste.py --input draft.md --profile style-profile.json --json
"""

import argparse
import json
import math
import os
import re
import sys

VERSION = "1.4.3"

# Force UTF-8 console output so emoji/Chinese never crash on GBK (Windows) or ASCII (LANG=C) terminals
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HIGH_RISK_CLICHES = [
    "赋能", "抓手", "闭环生态", "范式转移", "降维打击", "底层逻辑",
    "值得一提的是", "不可否认", "毫无疑问", "显而易见", "总而言之",
    "综上所述", "归根结底", "换言之", "换句话说", "众所周知", "话不多说",
    "说白了", "这意味着", "意味着什么", "本质上", "不难发现", "总的来说",
    "让我们一起", "让我们来看看", "接下来让我们", "今天我们就来深入探讨",
    "随着人工智能的飞速发展", "随着技术的不断发展", "随着技术的不断进步",
    "在这个信息爆炸的时代", "在这个快节奏的时代", "在当今",
    "史无前例", "颠覆性", "革命性", "令人惊叹", "重塑", "全方位",
]

MEDIUM_RISK_PATTERNS = [
    ("空洞副词", r"(极大地|显著地|深度地|无缝地|高效地|全面地|充分地|有力地)"),
    ("机械过渡", r"(与此同时|不仅如此|除此之外|更进一步地说|由此可见|基于以上分析)"),
    ("公文/汇报腔", r"(旨在|致力于|依托于|聚焦于|助力|凸显|彰显|践行|落地生根)"),
    ("教科书科普腔", r"(下面我来(?:简单)?介绍|下面我们来(?:简单)?了解|在正式开始之前|首先需要了解什么是)"),
    ("说教/和稀泥腔", r"(是一把双刃剑|辩证地看待|希望对大家有所帮助|如果你觉得(?:这篇文章)?有用)"),
    ("强行升华结尾", r"(未来已来|拥抱变化|拥抱AI|期待在评论区|欢迎点赞转发收藏|星辰大海|开启新篇章)"),
    ("套路排比句", r"不是[^。！？\n]{2,20}而是[^。！？\n]{2,25}"),
    ("空泛工具名", r"(某个(?:AI)?(?:工具|模型|软件|平台)|某款(?:AI)?(?:工具|软件)|相关技术|一款强大的)"),
    ("假设性编造", r"(比如有一次|举个例子[，,]?有一次|假设你有一个)"),
    ("摘要/报道腔", r"(?:本文(?:将)?(?:拆解|剖析|探讨|带你|梳理|总结|介绍)|这篇文章(?:将)?(?:带你|为你|帮你|拆解)|并给出(?:一份|一套))"),
    ("元话术表演", r"(?:先站到[^。！？\n]{1,12}一边|说句公道话|这里顺手提一句[^。！？\n]{0,12}[，,]?其实就)"),
    ("强行类比腔", r"(?:这一招|这(?:个机制|套方案|种做法))很像[^。！？\n]{2,18}"),
    ("书面/翻译腔", r"(?:症结(?:都在|在于)|正面解了|确凿[^。！？\n]{0,2}证据|提供(?:了)?有力(?:的)?支撑|形成(?:了)?良好(?:的)?)"),
    ("对称排比套话", r"(?:一方面[^。！？\n]{2,25}另一方面|既要[^。！？\n]{2,20}又要|这不仅是[^。！？\n]{2,20}更是|是[^。！？\n]{2,15}的基石[，,]?是[^。！？\n]{2,15}的保障)"),
    ("空洞夸饰词", r"(?:深度解析|显著提升|日益增长|至关重要|不可或缺|让我们携手共进)"),
]

# General AI colloquial-kit transition words (user's own habitual transitions from --profile are exempted)
COLLOQUIAL_KIT_WORDS = [
    "坦率讲", "更坑的是", "画风变了", "丑话说在前面", "光说不练假把式",
    "好消息是", "坏消息是", "说实话", "顺便说一句", "退一步讲",
    "换个角度看", "老实说", "讲真", "不卖关子", "直接上干货", "重点来了",
]

# Guard against verbatim copying of demo artifacts from writing-style-dna.md / style-examples.md
STYLE_EXAMPLE_LEAKS = [
    "xiangqi.html",
    "1072 行代码",
    "咸鱼和某宝的报价从 30 块到 5000 块",
    "整理的那批 30 份日志",
]

PLACEHOLDER_PATTERN = re.compile(r"(?:\[待补[^\]]*\]|（待补[^）]*）|\(待补[^)]*\))")

# P0 #2: 3-tier evidence grading
FIRST_HAND_PATTERNS = [
    r"(?:我(?:自己|这边|平时|昨晚|上周|刚才|实测|亲测|跑|试|测|踩|花|用|改|配)|自己(?:跑|试|测|踩|花|配)|本地(?:跑|测|试)|实测(?:下来|结果|耗时|用时|只用了|跑完)|亲测)[^。！？\n]{0,20}(?:\d+(?:\.\d+)?\s*(?:GB|MB|KB|TB|%|ms|s|秒|分钟|小时|天|行|个|次|元|美元|倍|份|条|轮|遍)|报错|失败|卡死|崩了|超时|回滚|翻车|拦截|拒绝)",
    r"(?:从\s*\d+(?:\.\d+)?\s*(?:GB|MB|KB|TB|%|ms|s|秒|分钟|小时|天|行|个|次|元|倍)[^。！？\n]{0,10}(?:降到|涨到|缩到|升到|提到|变成|跌到|压到|→)\s*\d+|\d+(?:\.\d+)?\s*(?:GB|MB|KB|TB|%|ms|s|秒|分钟|小时)\s*→\s*\d+)",
    r"(?:errcode\s*[:=]?\s*\d+|exit\s*code\s*[:=]?\s*[1-9]\d*|HTTP\s*[45]\d{2}|Traceback|Permission denied|EACCES|ENOENT|OOM|CUDA out of memory|报错[：:「\"'][^。！？\n]{2,35})",
    r"(?:实测环境|测试环境|跑了\s*\d+\s*(?:次|遍|轮|个|份)|测了\s*\d+\s*(?:次|遍|轮|个|份)|耗时\s*\d+(?:\.\d+)?\s*(?:ms|s|秒|分钟|小时)|只用了\s*\d+(?:\.\d+)?\s*(?:ms|s|秒|分钟|小时)|替代\s*\d+\s*(?:分钟|小时))",
]

SECOND_HAND_PATTERNS = [
    r"\d+(?:\.\d+)?\s*(?:GB|MB|KB|TB|%|ms|s|秒|分钟|小时|天|行|个|次|元|美元|倍|万|亿)",
    r"v\d+\.\d+(?:\.\d+)?",
    r"https?://[^\s\)\"']+",
]

FORMAT_ONLY_PATTERNS = [
    r"`[^`]{2,45}`",
    r"(?:~\/|[A-Za-z]:\\|\/[a-zA-Z0-9_\-\.]+){1,}",
]

# P0 #3: Generic third-party attribution detector (less reliant on hardcoded vendor names)
ATTRIBUTION_RE = re.compile(
    r"(?:官方(?:称|表示|公开|介绍|文档|案例|数据|给出|宣称|透露|披露|发布|博客)"
    r"|据(?:报道|统计|介绍|披露|了解|测算|官方)"
    r"|数据显示|公开(?:的)?(?:案例|资料|报告|数据|基准|测试)"
    r"|(?:案例|报告|论文|原文|文档|博客)(?:里|中)?(?:提到|指出|显示|介绍|公布|宣称)"
    r"|(?:作者|团队|研发方|厂商)(?:称|表示|指出|披露|介绍|宣称)"
    r"|(?:指出|宣称|透露|披露|声称|表示)[：:，,]"
    r"|[A-Z][a-zA-Z0-9]{2,}\s*(?:在案例里|在报告中|官方|公开|推出|发布|宣称|表示|称|指出|基于|搭了|做了|开源))"
)

# Digest mode: independent engineering judgment / trade-off signals
JUDGMENT_RE = re.compile(
    r"(?:永远用|别用|不要用|别拿|宁可[^。！？\n]{1,12}也别|没必要|真别|建议(?:先|按|把|直接)|不适合|更适合"
    r"|铁律|前提是|代价是|关键(?:取舍|在于)|最大(?:的)?坑|绕不开|风险在于|盲区在于|得先想清楚)"
)

CANONICAL_SEQUENCES = {
    "上手实操型": [
        ["L", "C", "S", "M", "P", "E"],
        ["L", "O", "C", "S", "M", "P", "E"],
        ["L", "C", "S", "P", "E"],
        ["L", "C", "S", "M", "E"],
    ],
    "痛点排雷型": [
        ["L", "S", "M", "P", "E"],
        ["L", "C", "S", "M", "P", "E"],
    ],
    "对比实测型": [
        ["L", "S", "M", "E"],
        ["L", "C", "S", "M", "E"],
    ],
    "避坑方法论型": [
        ["L", "O", "S", "P", "E"],
        ["L", "O", "C", "S", "P", "E"],
        ["L", "O", "S", "M", "P", "E"],
    ],
}


def _std(vals):
    if len(vals) < 2:
        return 0.0
    mean = sum(vals) / float(len(vals))
    var = sum((x - mean) ** 2 for x in vals) / float(len(vals))
    return math.sqrt(var)


def _classify_section_slot(heading, body_signals):
    h = heading.strip()
    if re.search(r"(什么时候|别折腾|谁不|小团队|不必|先说清楚|对立)", h):
        return "O"
    if re.search(r"(避坑|踩坑|预防针|注意|边界|红线|别动|能动|风险)", h):
        return "P"
    if re.search(r"(实测|效果|数据|指标|对比|值不值|复盘|结果|怎么看|验收)", h):
        return "M"
    if re.search(r"(步骤|上手|实操|配置|怎么配|抄作业|接入|排查|实验|过程|骨架|第一|第二|第三|第四)", h):
        return "S"
    if re.search(r"(一句话|是什么|原理|背景|先搞清楚|看懂|为什么|机制)", h):
        return "C"
    # Content-assisted fallback when heading avoids template keywords
    if body_signals.get("has_code") or body_signals.get("has_prompt"):
        return "S"
    if body_signals.get("has_metrics") or body_signals.get("has_table"):
        return "M"
    if body_signals.get("has_warn"):
        return "P"
    return "X"


def load_document(path):
    """Load Markdown (.md) or spec JSON (.json) into structured lines, paragraphs, components & sections."""
    ext = os.path.splitext(path)[1].lower()
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read()

    lines = []
    paragraphs = []
    components = set()
    sections_meta = []  # [{"heading": str, "signals": dict}]
    has_lead = False
    has_summary_ending = False

    if ext == ".json":
        spec = json.loads(raw)
        if spec.get("lead"):
            has_lead = True
        for top_key in ("title", "subtitle", "lead", "footer"):
            if spec.get(top_key):
                txt = str(spec[top_key])
                lines.append((top_key, txt))
                if top_key == "lead":
                    paragraphs.append((top_key, txt))
        for s_idx, sec in enumerate(spec.get("sections", []), 1):
            h_txt = sec.get("heading", "")
            sig = {"has_code": False, "has_prompt": False, "has_metrics": False, "has_table": False, "has_warn": False}
            if h_txt:
                lines.append((f"section[{s_idx}].heading", h_txt))
            for b_idx, blk in enumerate(sec.get("blocks", []), 1):
                bt = blk.get("t", "p")
                loc = f"section[{s_idx}].block[{b_idx}]"
                if bt == "prompt":
                    components.add("prompt_card")
                    sig["has_prompt"] = True
                    continue
                if bt == "code":
                    sig["has_code"] = True
                    continue
                if bt == "img":
                    continue
                if bt == "flow":
                    components.add("flow_bar")
                if bt == "metrics":
                    components.add("metrics_card")
                    sig["has_metrics"] = True
                    parts = []
                    for item in blk.get("items", []):
                        if isinstance(item, dict):
                            parts.extend(str(item.get(k, "")) for k in ("label", "value", "note") if item.get(k))
                        else:
                            parts.append(str(item))
                    if parts:
                        lines.append((loc, "| " + " | ".join(parts) + " |"))
                    continue
                if bt == "table":
                    components.add("data_table")
                    sig["has_table"] = True
                    headers = [str(h) for h in blk.get("headers", []) if h]
                    if headers:
                        lines.append((f"{loc}.headers", "| " + " | ".join(headers) + " |"))
                    for r_idx, row in enumerate(blk.get("rows", []), 1):
                        cells = [str(c) for c in row if c]
                        if cells:
                            lines.append((f"{loc}.row[{r_idx}]", "| " + " | ".join(cells) + " |"))
                    continue
                txt = blk.get("text", "")
                if isinstance(blk.get("items"), list):
                    if blk.get("style") == "check" or any(str(x).lstrip().startswith(("✅", "⚠️")) for x in blk["items"]):
                        components.add("emoji_checklist")
                    txt = " ".join(str(x) for x in blk["items"])
                if txt:
                    if "⚠️" in txt:
                        sig["has_warn"] = True
                    if "🎯" in txt and "总结一句话" in txt:
                        components.add("summary_one_liner")
                        has_summary_ending = True
                    lines.append((loc, txt))
                    if bt in ("p", "note", "quote"):
                        paragraphs.append((loc, txt))
            if h_txt:
                sections_meta.append({"heading": h_txt, "signals": sig})
        return {
            "lines": lines,
            "paragraphs": paragraphs,
            "components": components,
            "sections_meta": sections_meta,
            "has_lead": has_lead,
            "has_summary_ending": has_summary_ending,
        }

    # Markdown parsing
    raw_lines = raw.splitlines()
    start_idx = 0
    if raw_lines and raw_lines[0].strip() == "---":
        for fm_i in range(1, len(raw_lines)):
            if raw_lines[fm_i].strip() == "---":
                for k_i in range(1, fm_i):
                    fm_m = re.match(r"^(title|subtitle|lead)\s*:\s*(.+)$", raw_lines[k_i].strip())
                    if fm_m:
                        val = fm_m.group(2).strip().strip("\"'")
                        lines.append((f"L{k_i + 1}", val))
                        if fm_m.group(1) == "lead":
                            has_lead = True
                            paragraphs.append((f"L{k_i + 1}", val))
                start_idx = fm_i + 1
                break

    in_code = False
    seen_heading = False
    para_buf = []
    para_start_loc = ""
    cur_sig = None

    def flush_para():
        nonlocal para_start_loc
        if para_buf:
            paragraphs.append((para_start_loc, " ".join(para_buf)))
            para_buf.clear()
            para_start_loc = ""

    for offset, line in enumerate(raw_lines[start_idx:], start_idx + 1):
        stripped = line.strip()
        loc = f"L{offset}"
        if stripped.startswith("```"):
            flush_para()
            if not in_code:
                fence_lang = stripped[3:].strip().lower()
                if fence_lang.startswith("prompt"):
                    components.add("prompt_card")
                    if cur_sig is not None:
                        cur_sig["has_prompt"] = True
                elif fence_lang.startswith("metrics"):
                    components.add("metrics_card")
                    if cur_sig is not None:
                        cur_sig["has_metrics"] = True
                elif fence_lang.startswith("flow"):
                    components.add("flow_bar")
                else:
                    if cur_sig is not None:
                        cur_sig["has_code"] = True
            in_code = not in_code
            continue
        if in_code:
            continue
        if not stripped or stripped in ("---", "***", "___"):
            flush_para()
            continue
        if stripped.startswith("📝") and ("：" in stripped or ":" in stripped):
            flush_para()
            components.add("prompt_card")
            if cur_sig is not None:
                cur_sig["has_prompt"] = True
            continue

        lines.append((loc, stripped))

        if re.match(r"^##\s+", stripped):
            flush_para()
            seen_heading = True
            cur_sig = {"has_code": False, "has_prompt": False, "has_metrics": False, "has_table": False, "has_warn": False}
            sections_meta.append({"heading": re.sub(r"^##\s+", "", stripped).strip(), "signals": cur_sig})
            continue
        if re.match(r"^###?\s+", stripped):
            flush_para()
            continue
        if stripped.startswith("|"):
            flush_para()
            if not re.match(r"^\|[\s:\-|]+\|$", stripped):
                components.add("data_table")
                if cur_sig is not None:
                    cur_sig["has_table"] = True
            continue

        if not seen_heading and (stripped.startswith(">") or stripped.startswith("导读")):
            has_lead = True

        if "⚠️" in stripped and cur_sig is not None:
            cur_sig["has_warn"] = True

        if "🎯" in stripped and "总结一句话" in stripped:
            components.add("summary_one_liner")
            has_summary_ending = True

        if re.match(r"^[-*+]\s+(?:\[[xX]\]|✅|⚠️)", stripped):
            components.add("emoji_checklist")

        if stripped.count("→") >= 2 and "✅" in stripped:
            components.add("flow_bar")

        if stripped.startswith((">", "-", "*", "+")) or re.match(r"^\d+\.\s+", stripped):
            flush_para()
            clean = re.sub(r"^(?:>\s*|[-*+]\s+|\d+\.\s+)", "", stripped)
            paragraphs.append((loc, clean))
        else:
            if not para_start_loc:
                para_start_loc = loc
            para_buf.append(stripped)

    flush_para()
    return {
        "lines": lines,
        "paragraphs": paragraphs,
        "components": components,
        "sections_meta": sections_meta,
        "has_lead": has_lead,
        "has_summary_ending": has_summary_ending,
    }


def analyze(doc, profile=None, mode="hands-on"):
    lines = doc["lines"]
    paragraphs = doc["paragraphs"]
    components = sorted(doc["components"])
    sections_meta = doc["sections_meta"]

    lt = (profile or {}).get("lint_thresholds", {}) if isinstance(profile, dict) else {}
    max_sent_len = int(lt.get("max_sentence_cn_chars", 48))
    min_ev_per_k = float(lt.get("min_evidence_per_1000_chars", 6.0))
    max_bold_per_k = float(lt.get("max_bold_per_1000_chars", 25.0))
    allow_words = set(lt.get("allow_words", []) or [])
    extra_ban_words = [w for w in (lt.get("extra_ban_words", []) or []) if w]

    # Exempt user's own signature transitions from AI colloquial-kit rotation check
    user_transitions = set()
    if isinstance(profile, dict):
        for item in (profile.get("signature_transitions") or []):
            if isinstance(item, dict) and item.get("phrase"):
                user_transitions.add(item["phrase"])
    active_colloquial_kit = [w for w in COLLOQUIAL_KIT_WORDS if w not in user_transitions and w not in allow_words]

    active_high_risk = [w for w in HIGH_RISK_CLICHES if w not in allow_words]
    for ew in extra_ban_words:
        if ew not in active_high_risk:
            active_high_risk.append(ew)

    high_hits = []
    med_hits = []
    long_sentences = []
    placeholders = []
    parallel_lists = []
    first_hand_hits = []
    colloquial_kit_counts = {}
    sequence_markers = 0
    contrast_count = 0
    total_cn_chars = 0
    bold_segments = 0

    second_hand_count = 0
    format_only_count = 0

    total_sentences = 0
    attribution_sentences = 0
    judgment_sentences = 0
    sentence_lengths = []
    para_lengths = []
    single_sentence_paras = 0

    seq_re = re.compile(r"(?:^|[。！？!?；;\n]|^[-*+\d.、]+\s*)(?:首先|其次|再次|再者|此外|最后)[，,：:]")
    list_item_re = re.compile(r"^(?:[-*+]|\d+\.)\s+(?:[✅⚠️💡🎯🔑⚡]\s*)?(?:\*\*)?([「“\"']?[\u4e00-\u9fff])")
    bold_num_re = re.compile(r"^\*\*第[一二三四五][，,、：:]")

    current_run = []
    section_count = 0
    current_sec_has_structured = False
    structured_sections = 0

    def _flush_list_run():
        if len(current_run) >= 3:
            leads = [c for _, c, _ in current_run]
            freq = {}
            for ch in leads:
                freq[ch] = freq.get(ch, 0) + 1
            for ch, cnt in freq.items():
                if cnt >= 3:
                    locs = [l for l, c, _ in current_run if c == ch]
                    parallel_lists.append({
                        "loc": "{}–{}".format(locs[0], locs[-1]),
                        "prefix": ch,
                        "count": cnt,
                    })
                    break
        current_run.clear()

    for loc, text in lines:
        total_cn_chars += len(re.findall(r"[\u4e00-\u9fff]", text))
        bold_segments += len(re.findall(r"\*\*(.+?)\*\*", text))

        if re.match(r"^##\s+", text) or loc.endswith(".heading"):
            _flush_list_run()
            if section_count > 0 and current_sec_has_structured:
                structured_sections += 1
            section_count += 1
            current_sec_has_structured = False
        else:
            lm = list_item_re.match(text)
            if lm:
                lead_ch = lm.group(1).lstrip("「“\"'")
                current_run.append((loc, lead_ch, text[:50]))
                current_sec_has_structured = True
            else:
                _flush_list_run()
                if bold_num_re.match(text):
                    current_sec_has_structured = True

        for pm in PLACEHOLDER_PATTERN.finditer(text):
            placeholders.append({"loc": loc, "placeholder": pm.group(0)})

        # P0 #2: 3-tier evidence counting (capture matched first-hand snippets for human verification)
        for pat in FIRST_HAND_PATTERNS:
            for fm in re.finditer(pat, text):
                first_hand_hits.append({"loc": loc, "match": fm.group(0)[:48]})
        for pat in SECOND_HAND_PATTERNS:
            second_hand_count += len(re.findall(pat, text))
        for pat in FORMAT_ONLY_PATTERNS:
            format_only_count += len(re.findall(pat, text))

        sequence_markers += len(seq_re.findall(text))

        for word in active_high_risk:
            if word in text:
                high_hits.append({"loc": loc, "word": word, "snippet": text[:60]})

        for leak in STYLE_EXAMPLE_LEAKS:
            if leak in text:
                high_hits.append({"loc": loc, "word": "照搬示例库:" + leak, "snippet": text[:60]})

        for label, pat in MEDIUM_RISK_PATTERNS:
            for m in re.finditer(pat, text):
                if label == "套路排比句":
                    contrast_count += 1
                    if contrast_count <= 1:
                        continue
                med_hits.append({"loc": loc, "type": label, "match": m.group(0), "snippet": text[:60]})

        for kw in active_colloquial_kit:
            cnt = text.count(kw)
            if cnt:
                colloquial_kit_counts[kw] = colloquial_kit_counts.get(kw, 0) + cnt

        if not text.startswith(("📝", "```", "|", "##", "###")) and not loc.endswith(".heading"):
            for seg in re.split(r"[。！？!?；;\n]", text):
                seg_s = seg.strip()
                cn_len = len(re.findall(r"[\u4e00-\u9fff]", seg_s))
                if cn_len >= 4:
                    total_sentences += 1
                    sentence_lengths.append(cn_len)
                    if ATTRIBUTION_RE.search(seg_s):
                        attribution_sentences += 1
                    if JUDGMENT_RE.search(seg_s):
                        judgment_sentences += 1
                if cn_len > max_sent_len:
                    long_sentences.append({"loc": loc, "cn_len": cn_len, "snippet": seg_s[:55] + "…"})

    for _loc, ptext in paragraphs:
        cn_p = len(re.findall(r"[\u4e00-\u9fff]", ptext))
        if cn_p >= 6:
            para_lengths.append(cn_p)
            p_sents = [s for s in re.split(r"[。！？!?；;\n]", ptext) if len(re.findall(r"[\u4e00-\u9fff]", s)) >= 4]
            if len(p_sents) == 1:
                single_sentence_paras += 1

    _flush_list_run()
    if section_count > 0 and current_sec_has_structured:
        structured_sections += 1
    template_symmetry = (section_count >= 4 and structured_sections >= 3 and (structured_sections / section_count) >= 0.65)

    # P1 #4 distribution metrics
    sent_mean = round(sum(sentence_lengths) / max(len(sentence_lengths), 1), 1)
    sent_std = round(_std(sentence_lengths), 1)
    sent_cv = round(sent_std / max(sent_mean, 1.0), 2)

    para_mean = round(sum(para_lengths) / max(len(para_lengths), 1), 1)
    para_std = round(_std(para_lengths), 1)
    para_cv = round(para_std / max(para_mean, 1.0), 2)
    single_para_ratio = round(single_sentence_paras / max(len(para_lengths), 1), 2)

    uniform_sentences = (len(sentence_lengths) >= 12 and (sent_std < 7.0 or sent_cv < 0.28))
    uniform_paragraphs = (len(para_lengths) >= 6 and para_cv < 0.32)
    imbalanced_single_para = (len(para_lengths) >= 8 and (single_para_ratio == 0.0 or single_para_ratio > 0.78))

    # P0 #3 mode-aware attribution & digest judgment checks
    attribution_ratio = round(attribution_sentences / max(total_sentences, 1), 3)
    attr_limit = 0.65 if mode == "digest" else 0.30
    high_attribution = (total_sentences >= 8 and attribution_ratio > attr_limit)
    digest_low_judgment = (mode == "digest" and total_cn_chars >= 600 and judgment_sentences < 2)

    # P1 #5 component density (max 2 kinds, including tables)
    component_overload = len(components) >= 3

    # P1 #6 colloquial kit rotation
    kit_total = sum(colloquial_kit_counts.values())
    kit_unique = len(colloquial_kit_counts)
    kit_diversity = round(kit_unique / max(kit_total, 1), 2)
    colloquial_rotation = (kit_unique >= 4 and kit_diversity >= 0.80)

    # P1 #7 content-assisted structure sequence fingerprint
    seq_slots = []
    if doc["has_lead"]:
        seq_slots.append("L")
    for sm in sections_meta:
        slot = _classify_section_slot(sm["heading"], sm["signals"])
        if slot != "X" and (not seq_slots or seq_slots[-1] != slot):
            seq_slots.append(slot)
    if doc["has_summary_ending"]:
        seq_slots.append("E")

    matched_archetype = ""
    if len(sections_meta) >= 4:
        for arch_name, templates in CANONICAL_SEQUENCES.items():
            if seq_slots in templates:
                matched_archetype = arch_name
                break

    # Compute AI-taste score (0 = natural human, 100 = heavy AI)
    score = 0
    score += len(high_hits) * 12
    score += len(med_hits) * 5
    if sequence_markers >= 3:
        score += 12
    score += min(12, len(parallel_lists) * 6)
    if template_symmetry:
        score += 6
    score += min(15, len(long_sentences) * 3)

    # P0 penalties
    placeholder_gate_failed = len(placeholders) > 1
    if placeholder_gate_failed:
        score += (len(placeholders) - 1) * 10

    first_hand_count = len(first_hand_hits)
    k_factor = max(total_cn_chars / 1000.0, 0.3)
    evidence_count = first_hand_count + second_hand_count
    evidence_per_k = round(evidence_count / k_factor, 1)
    bold_per_k = round(bold_segments / k_factor, 1)

    first_hand_gate_failed = (mode == "hands-on" and total_cn_chars >= 400 and first_hand_count < 3)
    if first_hand_gate_failed:
        score += 12
    elif mode == "digest" and total_cn_chars >= 400 and evidence_per_k < min_ev_per_k:
        score += 8

    if high_attribution:
        score += 12
        if attribution_ratio > attr_limit + 0.15:
            score += 6
    if digest_low_judgment:
        score += 10

    # P1 penalties
    if uniform_sentences:
        score += 8
    if uniform_paragraphs:
        score += 6
    if imbalanced_single_para:
        score += 4
    if component_overload:
        score += 8 + (len(components) - 3) * 4
    if colloquial_rotation:
        score += 10
    if matched_archetype:
        score += 8
    if total_cn_chars >= 400 and bold_per_k > max_bold_per_k:
        score += 6

    score = min(100, score)
    passed = (
        (score <= 20)
        and (len(high_hits) == 0)
        and (not placeholder_gate_failed)
        and (not first_hand_gate_failed)
    )

    return {
        "version": VERSION,
        "passed": passed,
        "mode": mode,
        "ai_taste_score": score,
        "total_cn_chars": total_cn_chars,
        "evidence": {
            "first_hand": first_hand_count,
            "first_hand_hits": first_hand_hits[:10],
            "second_hand": second_hand_count,
            "format_only": format_only_count,
            "verifiable_per_1000_chars": evidence_per_k,
            "first_hand_gate_failed": first_hand_gate_failed,
        },
        "evidence_count": evidence_count,
        "evidence_per_1000_chars": evidence_per_k,
        "attribution": {
            "total_sentences": total_sentences,
            "attribution_sentences": attribution_sentences,
            "ratio": attribution_ratio,
            "limit": attr_limit,
            "high_attribution": high_attribution,
            "judgment_sentences": judgment_sentences,
            "digest_low_judgment": digest_low_judgment,
        },
        "distribution": {
            "sentence_mean": sent_mean,
            "sentence_std": sent_std,
            "sentence_cv": sent_cv,
            "uniform_sentences": uniform_sentences,
            "para_mean": para_mean,
            "para_std": para_std,
            "para_cv": para_cv,
            "uniform_paragraphs": uniform_paragraphs,
            "single_sentence_para_ratio": single_para_ratio,
            "imbalanced_single_para": imbalanced_single_para,
        },
        "components": {
            "kinds": components,
            "count": len(components),
            "overload": component_overload,
        },
        "colloquial_kit": {
            "hits": colloquial_kit_counts,
            "total": kit_total,
            "unique": kit_unique,
            "diversity": kit_diversity,
            "rotation_warning": colloquial_rotation,
        },
        "structure": {
            "sequence": seq_slots,
            "matched_archetype": matched_archetype,
            "section_count": section_count,
            "structured_sections": structured_sections,
            "template_symmetry": template_symmetry,
        },
        "bold_segments": bold_segments,
        "bold_per_1000_chars": bold_per_k,
        "sequence_markers": sequence_markers,
        "parallel_lists": parallel_lists,
        "placeholder_gate_failed": placeholder_gate_failed,
        "thresholds": {
            "max_sentence_cn_chars": max_sent_len,
            "min_evidence_per_1000_chars": min_ev_per_k,
            "max_bold_per_1000_chars": max_bold_per_k,
        },
        "high_risk_hits": high_hits,
        "medium_risk_hits": med_hits,
        "long_sentences": long_sentences,
        "placeholders": placeholders,
    }


def print_report(result, path):
    status = "PASS ✅" if result["passed"] else "NEEDS POLISH ⚠️"
    ev = result["evidence"]
    attr = result["attribution"]
    dist = result["distribution"]
    comp = result["components"]
    kit = result["colloquial_kit"]
    st = result["structure"]

    print("=== 去 AI 化体检报告（v{}）：{} [mode={}] ===".format(VERSION, os.path.basename(path), result["mode"]))
    print("判定：{}  |  AI 味评分：{}/100（≤20、高危词=0、占位≤1、hands-on 一手细节≥3 放行）".format(
        status, result["ai_taste_score"]
    ))
    print("中文字数：{}  |  硬细节（一手 {} / 二手 {} / 格式 {}）  |  加粗锚点：{} 处".format(
        result["total_cn_chars"], ev["first_hand"], ev["second_hand"], ev["format_only"], result["bold_segments"]
    ))
    print("转述占比：{:.1f}%（上限 {:.0f}%）  |  独立判断句：{}  |  句长均值/标准差：{}/{} (CV={})  |  组件：{}/2".format(
        attr["ratio"] * 100, attr["limit"] * 100, attr["judgment_sentences"],
        dist["sentence_mean"], dist["sentence_std"], dist["sentence_cv"], comp["count"]
    ))

    if ev["first_hand_gate_failed"]:
        print("\n[P0 硬拦截：一手实测细节不足（{}/3）] 实战/评测文至少需 3 处一手细节且须对应素材清单；无一手素材请停下补料，或降级为 --mode digest 并在标题/导读明示「资料整理」。".format(
            ev["first_hand"]
        ))
    elif result["mode"] == "hands-on" and ev["first_hand_hits"]:
        print("\n[一手细节核对清单（请对照素材清单确认均来自真实素材，非编造）]")
        for fh in ev["first_hand_hits"][:6]:
            print("  - {}: {}".format(fh["loc"], fh["match"]))

    if result["placeholder_gate_failed"]:
        print("\n[P0 硬拦截：待补占位超限（{} 处，上限 1 处）] 请先补齐真实素材，或降级为资料整理型并删掉多余占位。".format(
            len(result["placeholders"])
        ))

    if attr["high_attribution"]:
        print("\n[P0 转述比例过高（{:.1f}% > {:.0f}%）] 建议补一手验证或增加拆解者自己的工程判断。".format(
            attr["ratio"] * 100, attr["limit"] * 100
        ))

    if attr["digest_low_judgment"]:
        print("\n[P0 资料整理缺独立判断（仅 {} 句）] 资料整理型不惩罚标注来源，但必须有作者自己的边界取舍或反面推演。".format(
            attr["judgment_sentences"]
        ))

    if result["high_risk_hits"]:
        print("\n[高危 AI 词命中（必须清除）]")
        for h in result["high_risk_hits"]:
            print("  - {} 命中「{}」: {}".format(h["loc"], h["word"], h["snippet"]))

    if result["medium_risk_hits"]:
        print("\n[中危 AI 味表达（建议改写）]")
        for m in result["medium_risk_hits"]:
            print("  - {} [{}]「{}」: {}".format(m["loc"], m["type"], m["match"], m["snippet"]))

    if dist["uniform_sentences"]:
        print("\n[P1 句长分布过齐预警] 句长标准差 {} / CV={}，长短变化不足，请穿插短句与叙述句。".format(
            dist["sentence_std"], dist["sentence_cv"]
        ))
    if dist["uniform_paragraphs"]:
        print("\n[P1 段落分布过齐预警] 段落字数 CV={} 偏低，建议合并或拆分制造起伏。".format(dist["para_cv"]))
    if dist["imbalanced_single_para"]:
        print("\n[P1 单句成段比例失衡] 单句独立成段占比 {:.0f}%，建议保留适度呼吸感（10%–55%）。".format(
            dist["single_sentence_para_ratio"] * 100
        ))

    if comp["overload"]:
        print("\n[P1 模板组件过载（{} 种 > 上限 2 种）] 命中：{}。请删减至 ≤ 2 种，避免流水线指纹。".format(
            comp["count"], "、".join(comp["kinds"])
        ))

    if kit["rotation_warning"]:
        print("\n[P1 口语套件轮换预警] 命中 {} 个非个人习惯口语词（共 {} 次，多样性 {}）：{}。".format(
            kit["unique"], kit["total"], kit["diversity"], "、".join(kit["hits"].keys())
        ))

    if st["matched_archetype"]:
        print("\n[P1 结构序列完全套模预警] 序列 `{}` 与「{}」默认模板重合，请至少调换、合并或砍掉一节。".format(
            "→".join(st["sequence"]), st["matched_archetype"]
        ))

    if result["sequence_markers"] >= 3:
        print("\n[结构警告] 检测到 {} 处「首先/其次/再次/最后」机械排比，建议改为步骤或 ①②③ 编号。".format(
            result["sequence_markers"]
        ))

    if result.get("parallel_lists"):
        print("\n[隐性排比警告] 检测到连续列表项同字开头（PPT 排比感）：")
        for pl in result["parallel_lists"]:
            print("  - {} 连续 {} 条以「{}」开头，建议打散句式或改写成自然段。".format(
                pl["loc"], pl["count"], pl["prefix"]
            ))

    if st["template_symmetry"]:
        print("\n[结构模板化预警] {}/{} 个章节均采用「清单/编号要点」结构，建议至少保留 1–2 个章节用纯自然段叙述。".format(
            st["structured_sections"], st["section_count"]
        ))

    th = result.get("thresholds", {})
    max_s = th.get("max_sentence_cn_chars", 48)
    min_e = th.get("min_evidence_per_1000_chars", 6.0)
    max_b = th.get("max_bold_per_1000_chars", 25.0)

    if result["long_sentences"]:
        print("\n[长难句预警（单句 >{} 汉字，建议拆短句）]".format(max_s))
        for ls in result["long_sentences"][:8]:
            print("  - {} ({}字): {}".format(ls["loc"], ls["cn_len"], ls["snippet"]))

    if result["mode"] == "digest" and result["total_cn_chars"] >= 400 and result["evidence_per_1000_chars"] < min_e:
        print("\n[细节密度偏低（<{}/千字）] 建议补充可核实的数据来源、版本号或出处链接。".format(min_e))

    if result["total_cn_chars"] >= 400 and result.get("bold_per_1000_chars", 0) > max_b:
        print("\n[加粗过密预警] 加粗锚点达 {}/千字（建议 ≤{}/千字），请削减次要加粗。".format(
            result["bold_per_1000_chars"], max_b
        ))

    if result.get("placeholders"):
        print("\n[待补标记汇总（共 {} 处，上限 1 处；发布排版前必须清零）]".format(len(result["placeholders"])))
        for ph in result["placeholders"]:
            print("  - {}: {}".format(ph["loc"], ph["placeholder"]))

    if result["passed"]:
        print("\n[提示] 静态体检已过；定稿前仍须完成「对抗审稿」（哪段像转述 / 哪句是套话 / 删掉哪节不影响阅读 / 单一厂商信源是否做了带后果推演的质疑）。")


def main():
    ap = argparse.ArgumentParser(description="Evidence & distribution-aware AI-taste linter for Chinese WeChat drafts.")
    ap.add_argument("--input", required=True, help="Path to draft .md or spec .json")
    ap.add_argument("--mode", choices=["hands-on", "digest"], default="hands-on",
                    help="hands-on (default, requires >=3 first-hand details) or digest (disclosed research summary)")
    ap.add_argument("--profile", default="", help="Optional calibrated style-profile.json from calibrate_style_profile.py")
    ap.add_argument("--json", action="store_true", help="Output JSON report")
    ap.add_argument("--no-fail", action="store_true", help="Always exit 0 even when draft needs polish")
    args = ap.parse_args()

    profile = None
    if args.profile:
        with open(args.profile, "r", encoding="utf-8") as pf:
            profile = json.load(pf)

    doc = load_document(args.input)
    result = analyze(doc, profile=profile, mode=args.mode)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_report(result, args.input)

    if not result["passed"] and not args.no_fail:
        sys.exit(2)


if __name__ == "__main__":
    main()
