#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Optional WeChat Official Account (微信公众号) Draft Box publisher.
IMPORTANT: Only run this script when the user EXPLICITLY asks to push/upload to WeChat Draft Box.
It ONLY creates/updates drafts (`/cgi-bin/draft/add` or `/cgi-bin/draft/update`) and NEVER mass-sends.

Features (Python 3.8+ stdlib only, zero pip dependencies):
  - Accepts rendered `--html`, or renders directly from `--markdown` / `--spec`
  - Extracts `#js_content` body and wraps typography styles for 1:1 WeChat editor fidelity
  - Automatically converts inline `data:image/...;base64,...` images (including `footer-qr.png`)
    to WeChat-hosted `mmbiz.qpic.cn` URLs via `/cgi-bin/media/uploadimg`
  - Uploads permanent cover image (`--cover`) via `/cgi-bin/material/add_material?type=image`
    or reuses an existing `--thumb-media-id`
  - Supports `--dry-run` offline payload & image validation without network requests

Credentials (checked in order: CLI flags -> --env-file -> environment variables):
  WECHAT_APPID / WECHAT_SECRET (or WECHAT_ACCESS_TOKEN)

Usage:
  python scripts/publish_wechat_draft.py --markdown draft.md --cover cover.jpg --dry-run
  python scripts/publish_wechat_draft.py --html article-body.html --title "文章标题" --cover cover.jpg
  python scripts/publish_wechat_draft.py --markdown draft.md --thumb-media-id "<MEDIA_ID>" --author "作者"
"""

import argparse
import base64
import hashlib
import html as html_mod
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import uuid

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

DEFAULT_API_BASE = "https://api.weixin.qq.com"

ERRCODE_HINTS = {
    40001: "AppSecret 错误或 access_token 无效，请核对 WECHAT_APPID / WECHAT_SECRET。",
    40007: "不合法的 media_id（封面图 thumb_media_id 必须是永久图片素材 ID）。",
    40013: "不合法的 AppID，请检查 WECHAT_APPID。",
    40125: "无效的 AppSecret，请在公众号后台「设置与开发 → 基本配置」核对。",
    40164: "当前机器出口 IP 未加入公众号 IP 白名单！请将报错中的 IP 添加到「公众号后台 → 设置与开发 → 基本配置 → IP 白名单」。",
    45009: "微信公众号接口今日调用次数已达上限。",
    48001: "该公众号缺少草稿箱/素材管理接口权限（请确认公众号类型及接口权限表）。",
}


class WeChatAPIError(RuntimeError):
    def __init__(self, errcode, errmsg, endpoint=""):
        self.errcode = errcode
        self.errmsg = errmsg
        self.endpoint = endpoint
        hint = ERRCODE_HINTS.get(errcode, "")
        msg = "WeChat API error {} at {}: {}".format(errcode, endpoint, errmsg)
        if hint:
            msg += "\n  [排查建议] " + hint
        super().__init__(msg)


def load_env_file(path):
    env = {}
    if not path or not os.path.isfile(path):
        return env
    with io.open(path, "r", encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            if s.startswith("export "):
                s = s[7:].strip()
            k, v = s.split("=", 1)
            env[k.strip()] = v.strip().strip("\"'")
    return env


def _api_json_request(url, payload=None, timeout=20):
    """Send GET or UTF-8 JSON POST (ensure_ascii=False required by WeChat MP API)."""
    if payload is None:
        req = urllib.request.Request(url, method="GET")
    else:
        raw_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=raw_bytes,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        text = resp.read().decode("utf-8", errors="replace")
    data = json.loads(text)
    errcode = data.get("errcode", 0)
    if errcode:
        raise WeChatAPIError(errcode, data.get("errmsg", ""), endpoint=url.split("?")[0])
    return data


def _api_multipart_upload(url, field_name, filename, content_type, file_bytes, timeout=30):
    """Upload binary image via multipart/form-data using Python stdlib only."""
    boundary = "----WeChatSkillBoundary" + uuid.uuid4().hex
    buf = io.BytesIO()
    buf.write(("--" + boundary + "\r\n").encode("utf-8"))
    disposition = 'Content-Disposition: form-data; name="{}"; filename="{}"\r\n'.format(field_name, filename)
    buf.write(disposition.encode("utf-8"))
    buf.write(("Content-Type: {}\r\n\r\n".format(content_type)).encode("utf-8"))
    buf.write(file_bytes)
    buf.write(("\r\n--" + boundary + "--\r\n").encode("utf-8"))

    req = urllib.request.Request(
        url,
        data=buf.getvalue(),
        headers={"Content-Type": "multipart/form-data; boundary=" + boundary},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        text = resp.read().decode("utf-8", errors="replace")
    data = json.loads(text)
    errcode = data.get("errcode", 0)
    if errcode:
        raise WeChatAPIError(errcode, data.get("errmsg", ""), endpoint=url.split("?")[0])
    return data


def get_access_token(api_base, appid, secret, use_stable=False):
    base = api_base.rstrip("/")
    if use_stable:
        url = "{}/cgi-bin/stable_token".format(base)
        data = _api_json_request(url, {
            "grant_type": "client_credential",
            "appid": appid,
            "secret": secret,
            "force_refresh": False,
        })
        return data["access_token"]
    url = "{}/cgi-bin/token?grant_type=client_credential&appid={}&secret={}".format(
        base, urllib.parse.quote(appid), urllib.parse.quote(secret)
    )
    data = _api_json_request(url)
    return data["access_token"]


def upload_permanent_cover(api_base, token, image_path):
    """Upload cover image via /cgi-bin/material/add_material?type=image -> media_id."""
    ext = os.path.splitext(image_path)[1].lower()
    mime = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".gif": "image/gif",
    }.get(ext, "image/png")
    filename = os.path.basename(image_path)
    if ext not in (".jpg", ".jpeg", ".png", ".gif"):
        filename = filename + ".png"
    with io.open(image_path, "rb") as f:
        raw = f.read()
    url = "{}/cgi-bin/material/add_material?access_token={}&type=image".format(
        api_base.rstrip("/"), urllib.parse.quote(token)
    )
    data = _api_multipart_upload(url, "media", filename, mime, raw)
    return data["media_id"]


def upload_inline_image_bytes(api_base, token, raw_bytes, mime="image/png", idx=1):
    """Upload inline article image via /cgi-bin/media/uploadimg -> mmbiz.qpic.cn URL."""
    ext = ".jpg" if "jpeg" in mime or "jpg" in mime else ".png"
    send_mime = "image/jpeg" if ext == ".jpg" else "image/png"
    filename = "article_img_{}{}".format(idx, ext)
    url = "{}/cgi-bin/media/uploadimg?access_token={}".format(
        api_base.rstrip("/"), urllib.parse.quote(token)
    )
    data = _api_multipart_upload(url, "media", filename, send_mime, raw_bytes)
    return data["url"]


def extract_wechat_body_and_meta(html_text):
    """Extract inner #js_content HTML (wrapped in outer typography section) + title/digest fallback."""
    title = ""
    h1_m = re.search(r'<h1[^>]*class=["\'][^"\']*rich_media_title[^"\']*["\'][^>]*>(.*?)</h1>', html_text, flags=re.DOTALL | re.IGNORECASE)
    if h1_m:
        title = html_mod.unescape(re.sub(r"<[^>]+>", " ", h1_m.group(1))).strip()
    if not title:
        t_m = re.search(r"<title>(.*?)</title>", html_text, flags=re.DOTALL | re.IGNORECASE)
        if t_m:
            title = html_mod.unescape(t_m.group(1)).strip()

    js_m = re.search(
        r'<div[^>]+id=["\']js_content["\'][^>]*style=["\']([^"\']*)["\'][^>]*>(.*)</div>\s*</div>\s*</body>',
        html_text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if js_m:
        wrapper_style = js_m.group(1).strip()
        inner = js_m.group(2).strip()
        content_html = '<section style="{}">{}</section>'.format(wrapper_style, inner)
    else:
        body_m = re.search(r"<body[^>]*>(.*)</body>", html_text, flags=re.DOTALL | re.IGNORECASE)
        content_html = (body_m.group(1) if body_m else html_text).strip()

    # Derive plain-text digest fallback from first paragraph / lead
    plain = html_mod.unescape(re.sub(r"<[^>]+>", " ", content_html))
    plain = re.sub(r"\s+", " ", plain).strip()
    digest = plain[:110]
    return content_html, title, digest


def replace_data_uri_images(content_html, api_base="", token="", dry_run=False):
    """Find all data:image/...;base64,... inside content_html and upload them (or count in dry-run)."""
    pattern = re.compile(r'src=(["\'])(data:image/([a-zA-Z0-9+.-]+);base64,([A-Za-z0-9+/=\s]+))\1')
    cache = {}
    upload_count = 0

    def _repl(m):
        nonlocal upload_count
        quote_ch = m.group(1)
        subtype = m.group(3).lower()
        b64_str = re.sub(r"\s+", "", m.group(4))
        raw_bytes = base64.b64decode(b64_str)
        digest_key = hashlib.sha256(raw_bytes).hexdigest()
        if digest_key in cache:
            return 'src={}{}{}'.format(quote_ch, cache[digest_key], quote_ch)
        upload_count += 1
        if dry_run:
            fake_url = "https://mmbiz.qpic.cn/dry_run_inline_{}.png".format(upload_count)
            cache[digest_key] = fake_url
            return 'src={}{}{}'.format(quote_ch, fake_url, quote_ch)
        mime = "image/jpeg" if subtype in ("jpg", "jpeg") else "image/png"
        remote_url = upload_inline_image_bytes(api_base, token, raw_bytes, mime=mime, idx=upload_count)
        cache[digest_key] = remote_url
        return 'src={}{}{}'.format(quote_ch, remote_url, quote_ch)

    updated_html = pattern.sub(_repl, content_html)
    return updated_html, upload_count


def prepare_from_source(args):
    """Build WeChat body HTML + metadata from --html, --markdown, or --spec."""
    import render_wechat_article as rwa

    default_qr = os.path.join(_SCRIPT_DIR, "..", "assets", "footer-qr.png")
    qr_path = ""
    if not args.no_footer_qr:
        qr_path = args.footer_qr or (default_qr if os.path.isfile(default_qr) else "")

    if args.html:
        with io.open(args.html, "r", encoding="utf-8") as f:
            raw_html = f.read()
        content_html, parsed_title, parsed_digest = extract_wechat_body_and_meta(raw_html)
        return {
            "title": args.title or parsed_title,
            "author": args.author,
            "digest": args.digest or parsed_digest,
            "content": content_html,
            "default_qr": default_qr,
        }

    if args.spec:
        base_dir = os.path.dirname(os.path.abspath(args.spec))
        with io.open(args.spec, "r", encoding="utf-8") as f:
            spec = json.load(f)
    else:
        base_dir = os.path.dirname(os.path.abspath(args.markdown))
        spec = rwa.parse_markdown_to_spec(args.markdown)

    fm_meta = spec.get("_meta", {}) if isinstance(spec, dict) else {}
    chosen_theme = args.theme or fm_meta.get("theme", "") or "violet"
    if chosen_theme not in rwa.THEMES:
        chosen_theme = "violet"
    theme = dict(rwa.THEMES[chosen_theme])

    doc = rwa.build_document(
        spec=spec,
        source_imgs=[],
        theme=theme,
        author=args.author or fm_meta.get("author", ""),
        date="",
        original=True,
        header=False,
        footer_qr=qr_path,
        base_dir=base_dir,
        link_footnotes=args.link_footnotes,
    )
    content_html, _t, parsed_digest = extract_wechat_body_and_meta(doc)
    raw_title = (args.title or spec.get("title", "")).replace("\n", " ").strip()
    raw_lead = re.sub(r"[`*_#>\[\]]+", "", spec.get("lead", "")).strip()
    return {
        "title": raw_title,
        "author": args.author or fm_meta.get("author", ""),
        "digest": (args.digest or raw_lead or parsed_digest)[:120],
        "content": content_html,
        "default_qr": default_qr,
    }


def main():
    ap = argparse.ArgumentParser(
        description="Push a rendered WeChat article to WeChat Official Account Draft Box (opt-in only, never mass-sends)."
    )
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--html", help="Path to rendered HTML file (article-body.html or article.html)")
    src.add_argument("--markdown", help="Path to Markdown draft (renders WeChat HTML automatically)")
    src.add_argument("--spec", help="Path to spec JSON (renders WeChat HTML automatically)")

    ap.add_argument("--title", default="", help="Article title (<=64 chars; auto-extracted from Markdown/spec/HTML if omitted)")
    ap.add_argument("--author", default="", help="Author name (<=16 chars, optional)")
    ap.add_argument("--digest", default="", help="Summary digest (<=120 chars; auto-derived from lead if omitted)")
    ap.add_argument("--content-source-url", default="", help="Original source URL (原文链接, optional)")

    ap.add_argument("--cover", default="", help="Path to cover image (.jpg/.png) to upload as permanent thumb_media_id")
    ap.add_argument("--thumb-media-id", default="", help="Existing permanent image media_id in WeChat MP for cover")
    ap.add_argument("--use-footer-as-cover", action="store_true", help="Fallback: upload assets/footer-qr.png as temporary placeholder cover if no cover provided")

    ap.add_argument("--theme", default="", choices=["", "violet", "tech-blue", "emerald", "slate"], help="Theme when rendering from --markdown/--spec")
    ap.add_argument("--link-footnotes", action="store_true", help="Enable external link footnotes when rendering from --markdown/--spec")
    ap.add_argument("--footer-qr", default="", help="Custom footer QR path when rendering from --markdown/--spec")
    ap.add_argument("--no-footer-qr", action="store_true", help="Disable footer QR when rendering from --markdown/--spec")

    ap.add_argument("--draft-media-id", default="", help="Optional existing draft media_id to update via /cgi-bin/draft/update (index 0)")
    ap.add_argument("--open-comment", action="store_true", help="Enable comments on the draft (need_open_comment=1)")
    ap.add_argument("--fans-only-comment", action="store_true", help="Only followers can comment (only_fans_can_comment=1)")

    ap.add_argument("--appid", default="", help="WeChat MP AppID (or set WECHAT_APPID)")
    ap.add_argument("--secret", default="", help="WeChat MP AppSecret (or set WECHAT_SECRET)")
    ap.add_argument("--access-token", default="", help="Pre-fetched WeChat MP access_token (or set WECHAT_ACCESS_TOKEN)")
    ap.add_argument("--env-file", default="", help="Optional .env file containing WECHAT_APPID / WECHAT_SECRET")
    ap.add_argument("--api-base", default="", help="WeChat API base URL (default: https://api.weixin.qq.com or WECHAT_API_BASE)")
    ap.add_argument("--stable-token", action="store_true", help="Use /cgi-bin/stable_token instead of /cgi-bin/token")
    ap.add_argument("--dry-run", action="store_true", help="Validate payload, title, cover, and inline image count offline without network requests")
    args = ap.parse_args()

    file_env = load_env_file(args.env_file)

    def _cfg(cli_val, key, default=""):
        return cli_val or file_env.get(key, "") or os.environ.get(key, "") or default

    api_base = _cfg(args.api_base, "WECHAT_API_BASE", DEFAULT_API_BASE)
    appid = _cfg(args.appid, "WECHAT_APPID")
    secret = _cfg(args.secret, "WECHAT_SECRET")
    token = _cfg(args.access_token, "WECHAT_ACCESS_TOKEN")
    thumb_media_id = _cfg(args.thumb_media_id, "WECHAT_THUMB_MEDIA_ID")

    prepared = prepare_from_source(args)
    title = prepared["title"].strip()
    if not title:
        sys.stderr.write("[ERR] Article title is empty. Pass --title \"文章标题\" or add `# 标题` in Markdown.\n")
        sys.exit(2)
    if len(title) > 64:
        sys.stderr.write("[WARN] Title exceeds WeChat's 64-char limit ({} chars); truncating to 64 chars.\n".format(len(title)))
        title = title[:64]

    author = (prepared["author"] or "").strip()[:16]
    digest = (prepared["digest"] or "").strip()[:120]

    cover_path = args.cover
    if not cover_path and not thumb_media_id and args.use_footer_as_cover:
        if os.path.isfile(prepared["default_qr"]):
            cover_path = prepared["default_qr"]

    if cover_path and not os.path.isfile(cover_path):
        sys.stderr.write("[ERR] Cover image file not found: {}\n".format(cover_path))
        sys.exit(2)

    if args.dry_run:
        updated_html, inline_img_count = replace_data_uri_images(prepared["content"], dry_run=True)
        summary = {
            "dry_run": True,
            "api_base": api_base,
            "action": "draft/update" if args.draft_media_id else "draft/add",
            "title": title,
            "author": author,
            "digest": digest,
            "content_bytes": len(updated_html.encode("utf-8")),
            "inline_base64_images_to_upload": inline_img_count,
            "cover_source": cover_path or thumb_media_id or "(missing: pass --cover or --thumb-media-id for live push)",
            "credentials_present": bool(token or (appid and secret)),
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if not thumb_media_id and not cover_path:
        sys.stderr.write(
            "[ERR] 微信公众号草稿箱要求提供封面图：请传入 `--cover <封面图路径>` 或 `--thumb-media-id <永久素材ID>`"
            "（若仅想先推正文占坑、稍后去后台换封面，可显式加 `--use-footer-as-cover`）。\n"
        )
        sys.exit(2)

    if not token:
        if not (appid and secret):
            sys.stderr.write(
                "[ERR] 未检测到微信公众号凭证。请设置环境变量 WECHAT_APPID 与 WECHAT_SECRET，"
                "或通过 `--env-file` / `--appid` / `--secret` / `--access-token` 传入。\n"
            )
            sys.exit(2)
        token = get_access_token(api_base, appid, secret, use_stable=args.stable_token)

    if not thumb_media_id:
        sys.stderr.write("[INFO] Uploading permanent cover image: {}\n".format(cover_path))
        thumb_media_id = upload_permanent_cover(api_base, token, cover_path)

    updated_html, inline_img_count = replace_data_uri_images(prepared["content"], api_base=api_base, token=token, dry_run=False)
    if inline_img_count:
        sys.stderr.write("[INFO] Uploaded {} inline image(s) to mmbiz.qpic.cn\n".format(inline_img_count))

    article_obj = {
        "title": title,
        "author": author,
        "digest": digest,
        "content": updated_html,
        "content_source_url": args.content_source_url,
        "thumb_media_id": thumb_media_id,
        "need_open_comment": 1 if args.open_comment else 0,
        "only_fans_can_comment": 1 if args.fans_only_comment else 0,
    }

    try:
        if args.draft_media_id:
            url = "{}/cgi-bin/draft/update?access_token={}".format(api_base.rstrip("/"), urllib.parse.quote(token))
            _api_json_request(url, {"media_id": args.draft_media_id, "index": 0, "articles": article_obj})
            result = {"status": "updated", "draft_media_id": args.draft_media_id, "thumb_media_id": thumb_media_id, "inline_images_uploaded": inline_img_count}
        else:
            url = "{}/cgi-bin/draft/add?access_token={}".format(api_base.rstrip("/"), urllib.parse.quote(token))
            resp = _api_json_request(url, {"articles": [article_obj]})
            result = {"status": "created", "draft_media_id": resp.get("media_id", ""), "thumb_media_id": thumb_media_id, "inline_images_uploaded": inline_img_count}
    except WeChatAPIError as exc:
        sys.stderr.write("[ERR] {}\n".format(exc))
        sys.exit(1)

    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.stderr.write("[OK] Draft {} in WeChat Official Account Draft Box (media_id={})\n".format(
        result["status"], result["draft_media_id"]
    ))


if __name__ == "__main__":
    main()
