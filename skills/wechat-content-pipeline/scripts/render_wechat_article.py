#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Render a WeChat Official Account (微信公众号) inline-styled standalone HTML article
from either a structured spec JSON (--spec) or a Markdown file (--markdown).

Optimized from wechat-article-style:
  - 100% inline styles, 677px WeChat desktop card width, WeChat-safe HTML tags
  - Rich practical blocks: p, h3, note (info/warn/tip), flow, prompt, code, list, metrics, quote, table, img
  - Theme presets (--theme violet|tech-blue|emerald|slate) + custom --accent
  - Generic Markdown link & URL rendering (no hardcoded URLs, safe around code blocks)
  - Auto base64 embedding for local images + automatic assets/footer-qr.png footer banner
  - Body-only mode (--no-header) for direct copy-paste into WeChat MP editor

Usage:
  python render_wechat_article.py --spec spec.json --output article.html --author Cratosw --date "2026年12月20日"
  python render_wechat_article.py --markdown draft.md --output article.html --no-header
"""

import argparse
import base64
import html as html_mod
import io
import json
import os
import re
import sys

# Force UTF-8 console output so Chinese never crashes on GBK (Windows) or ASCII (LANG=C) terminals
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

FONT_STACK = (
    "-apple-system,BlinkMacSystemFont,'Helvetica Neue','PingFang SC',"
    "'Hiragino Sans GB','Microsoft YaHei UI','Microsoft YaHei',Arial,sans-serif"
)
MONO_STACK = "Menlo,Consolas,'Liberation Mono','Courier New',monospace"

THEMES = {
    "violet": {
        "accent": "#7C66F2",
        "soft_bg": "#F5F2FF",
        "soft_text": "#5A4A9E",
        "flow_bg": "#F7F5FF",
        "flow_border": "#E3DBFB",
        "flow_text": "#6B5BD6",
        "metric_bg": "#FAF8FF",
    },
    "tech-blue": {
        "accent": "#2563EB",
        "soft_bg": "#EFF6FF",
        "soft_text": "#1E40AF",
        "flow_bg": "#F0F7FF",
        "flow_border": "#BFDBFE",
        "flow_text": "#1D4ED8",
        "metric_bg": "#F8FAFF",
    },
    "emerald": {
        "accent": "#059669",
        "soft_bg": "#ECFDF5",
        "soft_text": "#065F46",
        "flow_bg": "#F0FDF4",
        "flow_border": "#A7F3D0",
        "flow_text": "#047857",
        "metric_bg": "#F5FDF9",
    },
    "slate": {
        "accent": "#334155",
        "soft_bg": "#F8FAFC",
        "soft_text": "#334155",
        "flow_bg": "#F8FAFC",
        "flow_border": "#CBD5E1",
        "flow_text": "#1E293B",
        "metric_bg": "#F8FAFC",
    },
}

NOTE_TONES = {
    "warn": {"bg": "#FFF8EB", "border": "#D97706", "text": "#92400E"},
    "tip": {"bg": "#EFFAF3", "border": "#059669", "text": "#065F46"},
}


def inline_md(text, accent):
    """Safely render `code`, [label](url), **bold**, and bare https:// URLs to inline HTML."""
    if not text:
        return ""

    # 1. Stash inline code spans so ** or URLs inside code are untouched
    code_stash = []

    def _stash_code(m):
        code_html = (
            '<code style="background:#F4F4F5;color:#4B5563;border-radius:4px;'
            'padding:2px 6px;font-family:{mono};font-size:13px;">{c}</code>'
        ).format(mono=MONO_STACK, c=html_mod.escape(m.group(1)))
        code_stash.append(code_html)
        return "\x00CODE{}\x00".format(len(code_stash) - 1)

    text = re.sub(r"`([^`]+)`", _stash_code, text)

    # 2. Stash Markdown links [label](url)
    link_stash = []

    def _stash_link(m):
        label = html_mod.escape(m.group(1))
        url = html_mod.escape(m.group(2), quote=True)
        a_html = (
            '<a href="{u}" style="color:{a};text-decoration:underline;word-break:break-all;">{l}</a>'
        ).format(u=url, a=accent, l=label)
        link_stash.append(a_html)
        return "\x00LINK{}\x00".format(len(link_stash) - 1)

    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", _stash_link, text)

    # 3. Escape remaining HTML
    text = html_mod.escape(text)

    # 4. Auto-link bare https:// URLs
    text = re.sub(
        r"(https?://[^\s<>\"'）)]+)",
        lambda m: '<a href="{u}" style="color:{a};text-decoration:underline;word-break:break-all;">{u}</a>'.format(
            u=m.group(1), a=accent
        ),
        text,
    )

    # 5. Bold **...**
    text = re.sub(
        r"\*\*([^*\n]+)\*\*",
        r'<strong style="color:#1F2937;font-weight:700;">\1</strong>',
        text,
    )

    # 6. Restore stashed links and inline code
    for idx, val in enumerate(link_stash):
        text = text.replace("\x00LINK{}\x00".format(idx), val)
    for idx, val in enumerate(code_stash):
        text = text.replace("\x00CODE{}\x00".format(idx), val)

    return text


def image_to_data_uri(path):
    ext = os.path.splitext(path)[1].lower()
    mime = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".svg": "image/svg+xml",
    }.get(ext, "image/png")
    with io.open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    return "data:{};base64,{}".format(mime, b64)


def extract_source_images(source_html):
    if not source_html:
        return []
    with io.open(source_html, encoding="utf-8") as f:
        raw = f.read()
    return re.findall(r"src=['\"](data:image/[^'\"]+)['\"]", raw)


def resolve_image_src(src, base_dir):
    """Convert local image path to base64 data URI if file exists; otherwise return as-is."""
    if not src or src.startswith(("data:", "http://", "https://")):
        return src
    candidates = [src]
    if base_dir:
        candidates.append(os.path.join(base_dir, src))
    for p in candidates:
        if os.path.isfile(p):
            return image_to_data_uri(p)
    return src


def detect_note_tone(text, explicit_tone=""):
    if explicit_tone in ("info", "warn", "tip"):
        return explicit_tone
    stripped = text.lstrip()
    if stripped.startswith(("⚠", "❗", "🚨")):
        return "warn"
    if stripped.startswith(("🎯", "✅", "✔")):
        return "tip"
    return "info"


def parse_markdown_to_spec(md_path):
    """Convert a structured Markdown article into the internal spec dict."""
    with io.open(md_path, encoding="utf-8") as f:
        lines = f.read().splitlines()

    spec = {"title": "", "subtitle": "", "lead": "", "footer": "", "sections": []}
    current_sec = None
    i = 0
    n = len(lines)

    def ensure_section():
        nonlocal current_sec
        if current_sec is None:
            current_sec = {"heading": "", "blocks": []}
            spec["sections"].append(current_sec)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # H1 Title
        if stripped.startswith("# ") and not spec["title"]:
            spec["title"] = stripped[2:].strip()
            i += 1
            continue

        # Horizontal rule -> following non-empty line(s) at end become footer
        if stripped in ("---", "***", "___"):
            remaining = [l.strip() for l in lines[i + 1:] if l.strip()]
            if remaining and not any(l.startswith("## ") for l in remaining):
                spec["footer"] = " · ".join(remaining)
                break
            i += 1
            continue

        # H2 Section Heading
        if stripped.startswith("## "):
            current_sec = {"heading": stripped[3:].strip(), "blocks": []}
            spec["sections"].append(current_sec)
            i += 1
            continue

        # H3 Subheading
        if stripped.startswith("### "):
            ensure_section()
            current_sec["blocks"].append({"t": "h3", "text": stripped[4:].strip()})
            i += 1
            continue

        # Fenced code or prompt block
        if stripped.startswith("```"):
            lang = stripped[3:].strip().lower()
            buf = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1  # skip closing ```
            ensure_section()
            content = "\n".join(buf).strip("\n")
            if lang == "prompt":
                current_sec["blocks"].append({"t": "prompt", "label": "📝 可复制提示词（直接发给 AI）", "text": content})
            elif lang == "flow":
                current_sec["blocks"].append({"t": "flow", "text": content})
            else:
                current_sec["blocks"].append({"t": "code", "lang": lang, "text": content})
            continue

        # Blockquote -> lead (if before first H2 and lead is empty) or note/quote
        if stripped.startswith(">"):
            q_lines = []
            while i < n and lines[i].strip().startswith(">"):
                q_lines.append(lines[i].strip().lstrip(">").strip())
                i += 1
            q_text = "\n".join(q_lines).strip()
            if current_sec is None and not spec["lead"]:
                spec["lead"] = q_text
            else:
                ensure_section()
                if q_text.startswith(("💡", "⚠️", "⚠", "🎯", "✅", "📝")):
                    current_sec["blocks"].append({"t": "note", "text": q_text})
                else:
                    current_sec["blocks"].append({"t": "quote", "text": q_text})
            continue

        # Markdown Image ![caption](src)
        img_m = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", stripped)
        if img_m:
            ensure_section()
            current_sec["blocks"].append({"t": "img", "caption": img_m.group(1).strip(), "src": img_m.group(2).strip()})
            i += 1
            continue

        # Markdown Table
        if "|" in stripped and i + 1 < n and re.match(r"^\|?[\s:\-|]+\|?$", lines[i + 1].strip()):
            headers = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2
            rows = []
            while i < n and "|" in lines[i].strip():
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            ensure_section()
            current_sec["blocks"].append({"t": "table", "headers": headers, "rows": rows})
            continue

        # Unordered or ordered list
        if re.match(r"^([-*+]|\d+\.)\s+", stripped):
            is_ordered = bool(re.match(r"^\d+\.\s+", stripped))
            items = []
            while i < n and re.match(r"^([-*+]|\d+\.)\s+", lines[i].strip()):
                items.append(re.sub(r"^([-*+]|\d+\.)\s+", "", lines[i].strip()))
                i += 1
            ensure_section()
            current_sec["blocks"].append({"t": "list", "style": "number" if is_ordered else "bullet", "items": items})
            continue

        # Flow shorthand (contains 2+ arrows on a single short line)
        if stripped.count("→") >= 2 and len(stripped) <= 120:
            ensure_section()
            current_sec["blocks"].append({"t": "flow", "text": stripped})
            i += 1
            continue

        # Prompt paragraph starting with 📝
        if stripped.startswith("📝") and "：" in stripped:
            ensure_section()
            label, body = stripped.split("：", 1)
            current_sec["blocks"].append({"t": "prompt", "label": label.strip(), "text": body.strip()})
            i += 1
            continue

        # Regular paragraph
        if current_sec is None and not spec["lead"] and spec["title"]:
            spec["lead"] = stripped
        else:
            ensure_section()
            current_sec["blocks"].append({"t": "p", "text": stripped})
        i += 1

    return spec


def build_content(spec, source_imgs, theme, base_dir):
    accent = theme["accent"]
    p_style = 'style="margin:0 0 16px;"'
    h3_style = 'style="color:#262626;font-size:16px;font-weight:700;line-height:1.7;margin:22px 0 10px;"'
    img_style = (
        'style="display:block;max-width:100%;height:auto;border-radius:8px;'
        'margin:18px auto 6px;border:1px solid #EFEFEF;"'
    )

    out = []
    img_idx = 0

    for sec in spec.get("sections", []):
        heading = sec.get("heading", "").strip()
        if heading:
            out.append(
                '<section style="color:{a};font-size:17px;font-weight:700;line-height:1.6;'
                'margin:32px 0 14px;padding-left:10px;border-left:3px solid {a};display:block;">'
                '{h}</section>'.format(a=accent, h=inline_md(heading, accent))
            )

        for blk in sec.get("blocks", []):
            t = blk.get("t", "p")
            text = blk.get("text", "")

            if t == "p":
                if text.startswith("<img"):
                    if source_imgs and img_idx < len(source_imgs):
                        src = source_imgs[img_idx]
                    else:
                        m = re.search(r"src=['\"]([^'\"]+)['\"]", text)
                        src = resolve_image_src(m.group(1), base_dir) if m else ""
                    img_idx += 1
                    out.append('<p {p}><img src="{src}" {img}/></p>'.format(p=p_style, src=src, img=img_style))
                else:
                    out.append('<p {p}>{t}</p>'.format(p=p_style, t=inline_md(text, accent)))

            elif t == "img":
                if source_imgs and img_idx < len(source_imgs) and not blk.get("src"):
                    src = source_imgs[img_idx]
                else:
                    src = resolve_image_src(blk.get("src", ""), base_dir)
                img_idx += 1
                caption = blk.get("caption", "").strip()
                cap_html = ""
                if caption:
                    cap_html = (
                        '<span style="display:block;text-align:center;font-size:12px;'
                        'color:#8C8C8C;line-height:1.6;margin:4px 0 14px;">{c}</span>'
                    ).format(c=html_mod.escape(caption))
                out.append(
                    '<section style="margin:18px 0 16px;text-align:center;display:block;">'
                    '<img src="{src}" {img}/>{cap}</section>'.format(src=src, img=img_style, cap=cap_html)
                )

            elif t == "h3":
                out.append('<p {h}>{t}</p>'.format(h=h3_style, t=inline_md(text, accent)))

            elif t == "note":
                tone = detect_note_tone(text, blk.get("tone", ""))
                if tone in NOTE_TONES:
                    bg, border, fg = NOTE_TONES[tone]["bg"], NOTE_TONES[tone]["border"], NOTE_TONES[tone]["text"]
                else:
                    bg, border, fg = theme["soft_bg"], accent, theme["soft_text"]
                out.append(
                    '<section style="background:{bg};border-left:4px solid {bd};'
                    'border-radius:0 8px 8px 0;padding:12px 16px;color:{fg};'
                    'font-size:14.5px;line-height:1.9;margin:0 0 16px;display:block;">'
                    '{t}</section>'.format(bg=bg, bd=border, fg=fg, t=inline_md(text, accent))
                )

            elif t == "flow":
                out.append(
                    '<section style="background:{bg};border:1px solid {bd};border-radius:10px;'
                    'padding:14px 16px;color:{fg};font-size:14px;font-weight:600;line-height:2;'
                    'margin:0 0 18px;text-align:center;display:block;">{t}</section>'.format(
                        bg=theme["flow_bg"], bd=theme["flow_border"], fg=theme["flow_text"], t=inline_md(text, accent)
                    )
                )

            elif t == "prompt":
                label = blk.get("label", "📝 可复制提示词（发给 AI）")
                out.append(
                    '<section style="background:#FAFAFC;border:1px solid #E5E7EB;border-top:3px solid {a};'
                    'border-radius:8px;padding:14px 16px;margin:0 0 18px;display:block;">'
                    '<p style="margin:0 0 8px;font-size:14px;font-weight:700;color:{a};line-height:1.6;">{lbl}</p>'
                    '<p style="margin:0;font-size:14px;color:#374151;line-height:1.85;white-space:pre-wrap;'
                    'word-break:break-word;">{body}</p></section>'.format(
                        a=accent, lbl=inline_md(label, accent), body=html_mod.escape(text)
                    )
                )

            elif t == "code":
                lang = blk.get("lang", "").strip()
                lang_tag = ""
                if lang:
                    lang_tag = (
                        '<span style="display:block;font-size:11px;color:#9CA3AF;'
                        'margin-bottom:6px;text-transform:uppercase;letter-spacing:0.5px;">{}</span>'
                    ).format(html_mod.escape(lang))
                out.append(
                    '<section style="background:#1E2430;border-radius:8px;padding:14px 16px;'
                    'margin:0 0 18px;overflow-x:auto;display:block;">{tag}'
                    '<pre style="margin:0;font-family:{mono};font-size:13px;line-height:1.7;'
                    'color:#E5E7EB;white-space:pre;overflow-x:auto;"><code>{code}</code></pre>'
                    '</section>'.format(tag=lang_tag, mono=MONO_STACK, code=html_mod.escape(text))
                )

            elif t == "list":
                items = blk.get("items", [])
                lstyle = blk.get("style", "bullet")
                rows_html = []
                for idx, item in enumerate(items, 1):
                    if lstyle == "number":
                        marker = '<span style="color:{a};font-weight:700;margin-right:6px;">{i}.</span>'.format(a=accent, i=idx)
                    elif lstyle == "check":
                        marker = '<span style="margin-right:6px;">✅</span>'
                    else:
                        marker = '<span style="color:{a};font-weight:700;margin-right:8px;">•</span>'.format(a=accent)
                    rows_html.append(
                        '<p style="margin:0 0 8px;line-height:1.9;">{m}{txt}</p>'.format(
                            m=marker, txt=inline_md(str(item), accent)
                        )
                    )
                out.append(
                    '<section style="margin:0 0 14px;padding-left:2px;display:block;">{r}</section>'.format(
                        r="\n".join(rows_html)
                    )
                )

            elif t == "metrics":
                cards = blk.get("items", [])
                if cards:
                    w = int(100 / max(len(cards), 1))
                    cells = []
                    for c in cards:
                        cells.append(
                            '<td style="width:{w}%;background:{bg};border:1px solid {bd};'
                            'border-radius:8px;padding:12px 10px;text-align:center;vertical-align:top;">'
                            '<div style="font-size:12px;color:#6B7280;line-height:1.4;margin-bottom:4px;">{lbl}</div>'
                            '<div style="font-size:17px;font-weight:700;color:{a};line-height:1.4;">{val}</div>'
                            '{sub}</td>'.format(
                                w=w,
                                bg=theme["metric_bg"],
                                bd=theme["flow_border"],
                                a=accent,
                                lbl=html_mod.escape(str(c.get("label", ""))),
                                val=html_mod.escape(str(c.get("value", ""))),
                                sub=(
                                    '<div style="font-size:11.5px;color:#9CA3AF;margin-top:3px;">{}</div>'.format(
                                        html_mod.escape(str(c.get("note", "")))
                                    )
                                    if c.get("note")
                                    else ""
                                ),
                            )
                        )
                    out.append(
                        '<table style="width:100%;border-collapse:separate;border-spacing:8px 0;'
                        'margin:0 0 18px;"><tr>{}</tr></table>'.format("".join(cells))
                    )

            elif t == "quote":
                out.append(
                    '<section style="background:#F9FAFB;border-left:3px solid #D1D5DB;'
                    'padding:12px 16px;margin:0 0 16px;color:#4B5563;font-size:14.5px;'
                    'line-height:1.9;display:block;">{t}</section>'.format(t=inline_md(text, accent))
                )

            elif t == "table":
                headers = blk.get("headers", [])
                rows = blk.get("rows", [])
                th_html = "".join(
                    '<th style="background:{bg};color:{fg};font-weight:700;font-size:13.5px;'
                    'padding:9px 10px;border:1px solid {bd};text-align:left;">{h}</th>'.format(
                        bg=theme["soft_bg"], fg=theme["soft_text"], bd=theme["flow_border"], h=inline_md(str(h), accent)
                    )
                    for h in headers
                )
                tr_html = []
                for r_idx, row in enumerate(rows):
                    row_bg = "#FFFFFF" if r_idx % 2 == 0 else "#FAFAFC"
                    tds = "".join(
                        '<td style="background:{bg};color:#3E3E3E;font-size:13.5px;line-height:1.7;'
                        'padding:8px 10px;border:1px solid #EFEFEF;text-align:left;">{c}</td>'.format(
                            bg=row_bg, c=inline_md(str(c), accent)
                        )
                        for c in row
                    )
                    tr_html.append("<tr>{}</tr>".format(tds))
                out.append(
                    '<table style="width:100%;border-collapse:collapse;margin:0 0 18px;">'
                    '<thead><tr>{th}</tr></thead><tbody>{tb}</tbody></table>'.format(
                        th=th_html, tb="".join(tr_html)
                    )
                )

            else:
                out.append('<p {p}>{t}</p>'.format(p=p_style, t=inline_md(text, accent)))

    return "\n".join(out)


def build_document(spec, source_imgs, theme, author, date, original, header=True, footer_qr=None, base_dir=""):
    accent = theme["accent"]
    title_html = inline_md(spec.get("title", ""), accent).replace("\n", "<br/>")
    subtitle = spec.get("subtitle", "").strip()
    lead = inline_md(spec.get("lead", ""), accent)
    footer = inline_md(spec.get("footer", ""), accent)
    content = build_content(spec, source_imgs, theme, base_dir)

    meta_parts = []
    if original:
        meta_parts.append(
            '<span class="appmsg_title_tag" style="display:inline-block;color:#07C160;'
            'border:1px solid #07C160;border-radius:3px;font-size:12px;padding:0 4px;'
            'line-height:16px;margin-right:8px;">原创</span>'
        )
    if author:
        meta_parts.append(
            '<span class="rich_media_meta_text" style="margin-right:8px;">{a}</span>'.format(
                a=html_mod.escape(author)
            )
        )
    if date:
        meta_parts.append(
            '<em class="rich_media_meta_text" style="font-style:normal;">{d}</em>'.format(
                d=html_mod.escape(date)
            )
        )
    meta = "\n    ".join(meta_parts)

    subtitle_html = ""
    if subtitle:
        subtitle_html = (
            '\n  <p style="margin:10px 0 20px;font-size:14px;color:{a};'
            'letter-spacing:1px;text-align:center;">{s}</p>'
        ).format(a=accent, s=inline_md(subtitle, accent))

    head_title = html_mod.escape(spec.get("title", "").replace("\n", " ")) if header else ""
    header_block = ""
    if header:
        title_h1 = (
            '\n  <h1 class="rich_media_title" style="margin:0 0 10px;font-size:22px;'
            'font-weight:700;color:#000000;line-height:1.5;">{title}</h1>'
        ).format(title=title_html)
        meta_div = ""
        if meta:
            meta_div = (
                '\n  <div id="meta_content" class="rich_media_meta_list" '
                'style="margin:0 0 6px;font-size:14px;color:#999999;">\n    {meta}\n  </div>'
            ).format(meta=meta)
        header_block = title_h1 + meta_div + subtitle_html

    lead_html = ""
    if lead:
        lead_html = (
            '    <section style="background:{bg};border-left:4px solid {a};border-radius:0 8px 8px 0;'
            'padding:14px 16px;color:{fg};font-size:15px;line-height:1.9;margin:0 0 24px;'
            'display:block;">{lead}</section>\n'
        ).format(bg=theme["soft_bg"], a=accent, fg=theme["soft_text"], lead=lead)

    footer_html = ""
    if footer:
        footer_html = (
            '\n    <section style="border-top:1px solid #EFEFEF;margin-top:32px;padding-top:16px;'
            'text-align:center;font-size:13px;color:#8C8C8C;line-height:1.9;display:block;">'
            '{footer}</section>'
        ).format(footer=footer)

    qr_html = ""
    if footer_qr and os.path.isfile(footer_qr):
        qr_src = image_to_data_uri(footer_qr)
        top_border = "" if footer else "border-top:1px solid #EFEFEF;padding-top:20px;"
        qr_html = (
            '\n    <section style="margin:24px 0 0;{tb}text-align:center;display:block;">'
            '<img src="{src}" alt="关注公众号" style="display:inline-block;max-width:100%;'
            'height:auto;border-radius:8px;"/></section>'
        ).format(tb=top_border, src=qr_src)

    return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{head_title}</title>
</head>
<body style="margin:0;padding:0;background:#F2F2F2;font-family:{font};">
<div id="page-content" class="rich_media_area_primary" style="background:#FFFFFF;max-width:677px;margin:0 auto;padding:32px 24px 40px;box-shadow:0 0 20px rgba(0,0,0,0.06);">
  {header_block}
  <div id="js_content" class="rich_media_content" style="font-size:15px;color:#3E3E3E;line-height:2;letter-spacing:0.578px;text-align:justify;">
{lead_html}{content}{footer_html}{qr_html}
  </div>
</div>
</body>
</html>
""".format(
        head_title=head_title,
        font=FONT_STACK,
        header_block=header_block,
        lead_html=lead_html,
        content=content,
        footer_html=footer_html,
        qr_html=qr_html,
    )


def main():
    ap = argparse.ArgumentParser(description="Render a WeChat Official Account HTML article from JSON spec or Markdown.")
    src_group = ap.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--spec", help="Path to article spec JSON")
    src_group.add_argument("--markdown", help="Path to structured Markdown draft")

    ap.add_argument("--output", required=True, help="Output HTML path")
    ap.add_argument("--source", default="", help="Optional legacy HTML to extract embedded base64 images (by order)")
    ap.add_argument("--theme", default="violet", choices=sorted(THEMES.keys()), help="Color theme preset (default: violet)")
    ap.add_argument("--accent", default="", help="Optional custom hex accent color overriding theme")
    ap.add_argument("--author", default="", help="Author name in meta row")
    ap.add_argument("--date", default="", help="Date string in meta row")
    ap.add_argument("--no-original", action="store_true", help="Hide the 原创 badge")
    ap.add_argument("--no-header", action="store_true", help="Body-only mode: skip title, meta row, and subtitle")
    ap.add_argument("--footer-qr", default="", help="Path to footer QR image (defaults to skill assets/footer-qr.png)")
    ap.add_argument("--no-footer-qr", action="store_true", help="Explicitly disable the footer QR banner")
    args = ap.parse_args()

    if args.spec:
        base_dir = os.path.dirname(os.path.abspath(args.spec))
        with io.open(args.spec, encoding="utf-8") as f:
            spec = json.load(f)
    else:
        base_dir = os.path.dirname(os.path.abspath(args.markdown))
        spec = parse_markdown_to_spec(args.markdown)

    theme = dict(THEMES[args.theme])
    if args.accent:
        theme["accent"] = args.accent

    source_imgs = extract_source_images(args.source)

    qr_path = ""
    if not args.no_footer_qr:
        qr_path = args.footer_qr
        if not qr_path:
            script_dir = os.path.dirname(os.path.abspath(__file__))
            default_qr = os.path.join(script_dir, "..", "assets", "footer-qr.png")
            if os.path.isfile(default_qr):
                qr_path = default_qr

    doc = build_document(
        spec=spec,
        source_imgs=source_imgs,
        theme=theme,
        author=args.author,
        date=args.date,
        original=not args.no_original,
        header=not args.no_header,
        footer_qr=qr_path,
        base_dir=base_dir,
    )

    out_path = os.path.abspath(args.output)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with io.open(out_path, "w", encoding="utf-8") as f:
        f.write(doc)

    print(
        "[OK] Wrote {} ({} bytes, theme={}, header={}, footer_qr={})".format(
            args.output,
            len(doc),
            args.theme,
            "off" if args.no_header else "on",
            os.path.basename(qr_path) if qr_path else "none",
        )
    )


if __name__ == "__main__":
    main()
