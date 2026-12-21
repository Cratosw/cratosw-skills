#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Cross-agent installer & validator for the `wechat-content-pipeline` Agent Skill
(https://agentskills.io open standard). Python 3.8+ stdlib only.

Recommended: `npx skills add Cratosw/cratosw-skills` (supports 70+ agents).
This script is a zero-Node.js fallback that installs the same folder.

Usage:
  python install.py --list-agents
  python install.py --agent universal --verify            # ~/.agents/skills (Codex, Cursor, Qoder, Kimi Code, Gemini CLI, Copilot, OpenCode ...)
  python install.py --agent claude-code --agent codebuddy  # multiple agents at once
  python install.py --agent iflow --scope project          # ./.iflow/skills in current project
  python install.py --dir /custom/skills/root
  python install.py --agent universal --uninstall
  python install.py --validate-only                        # agentskills.io spec check
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

SKILL_NAME = "wechat-content-pipeline"
REPO_ROOT = os.path.dirname(os.path.abspath(__file__))
SOURCE_SKILL_DIR = os.path.join(REPO_ROOT, "skills", SKILL_NAME)

# agent-id: (display names, project skills dir, global skills dir)
# Paths follow https://github.com/vercel-labs/skills/blob/main/docs/agents.md
AGENTS = {
    "universal": (
        "Codex, Cursor, Qoder, Qoder CN, Kimi Code CLI, Gemini CLI, GitHub Copilot, OpenCode, "
        "Amp, Cline, Roo Code, Kilo Code, Windsurf, Warp, Zed, Goose, Junie, Kiro CLI, Qwen Code, "
        "Augment, Droid, Crush, OpenHands, Mistral Vibe, MiniMax Code, Tabnine CLI and more",
        ".agents/skills", "~/.agents/skills",
    ),
    "claude-code": ("Claude Code", ".claude/skills", "~/.claude/skills"),
    "codebuddy": ("CodeBuddy", ".codebuddy/skills", "~/.codebuddy/skills"),
    "iflow": ("iFlow CLI", ".iflow/skills", "~/.iflow/skills"),
    "antigravity": ("Antigravity", ".agents/skills", "~/.gemini/config/skills"),
    "trae": ("Trae", ".trae/skills", "~/.trae/skills"),
    "trae-cn": ("Trae CN", ".trae/skills", "~/.trae-cn/skills"),
    "lingma": ("Lingma (通义灵码)", ".lingma/skills", "~/.lingma/skills"),
    "codearts-agent": ("CodeArts Agent", ".codeartsdoer/skills", "~/.codeartsdoer/skills"),
    "continue": ("Continue", ".continue/skills", "~/.continue/skills"),
    "openclaw": ("OpenClaw", ".agents/skills", "~/.openclaw/skills"),
    "hermes-agent": ("Hermes Agent", ".agents/skills", "~/.hermes/skills"),
    "kode": ("Kode", ".kode/skills", "~/.kode/skills"),
    "neovate": ("Neovate", ".neovate/skills", "~/.neovate/skills"),
    "bob": ("IBM Bob", ".bob/skills", "~/.bob/skills"),
}

# Backward-compatible aliases
AGENT_ALIASES = {
    "claude": "claude-code", "codex": "universal", "cursor": "universal", "qoder": "universal",
    "kimi": "universal", "kimi-code": "universal", "gemini-cli": "universal", "agents": "universal",
    "copilot": "universal", "opencode": "universal",
}


def resolve_root(agent_id, scope, project_dir):
    _, proj_rel, global_path = AGENTS[agent_id]
    if scope == "project":
        return os.path.join(os.path.abspath(project_dir), *proj_rel.split("/"))
    return os.path.expanduser(global_path)


def ignore_junk(_directory, names):
    return [n for n in names if n in ("__pycache__", ".DS_Store", "Thumbs.db") or n.endswith(".pyc")]


def install_to(dest_root, dry_run=False):
    dest_dir = os.path.join(os.path.abspath(dest_root), SKILL_NAME)
    if dry_run:
        print("[DRY-RUN] Would install {} -> {}".format(SOURCE_SKILL_DIR, dest_dir))
        return dest_dir

    os.makedirs(os.path.dirname(dest_dir), exist_ok=True)
    if os.path.exists(dest_dir):
        shutil.rmtree(dest_dir)
    shutil.copytree(SOURCE_SKILL_DIR, dest_dir, ignore=ignore_junk)
    print("[OK] Installed {} -> {}".format(SKILL_NAME, dest_dir))
    return dest_dir


def uninstall_from(dest_root, dry_run=False):
    dest_dir = os.path.join(os.path.abspath(dest_root), SKILL_NAME)
    if not os.path.exists(dest_dir):
        print("[SKIP] Not installed at {}".format(dest_dir))
        return
    if dry_run:
        print("[DRY-RUN] Would remove {}".format(dest_dir))
        return
    shutil.rmtree(dest_dir)
    print("[OK] Uninstalled {}".format(dest_dir))


ALLOWED_FRONTMATTER_KEYS = {
    "name", "description", "license", "compatibility", "metadata", "allowed-tools"
}


def parse_simple_frontmatter(skill_md_path):
    """Parse YAML frontmatter of SKILL.md using Python stdlib only."""
    with open(skill_md_path, "r", encoding="utf-8") as f:
        text = f.read()
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("SKILL.md must begin with '---' YAML frontmatter")

    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        raise ValueError("SKILL.md frontmatter is missing closing '---'")

    fm_lines = lines[1:end_idx]
    body_lines = lines[end_idx + 1:]

    data = {}
    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        if not line.strip() or line.strip().startswith("#"):
            i += 1
            continue
        m = re.match(r"^([a-zA-Z0-9_-]+):\s*(.*)$", line)
        if not m:
            raise ValueError("Invalid frontmatter line: {}".format(line))
        key, val = m.group(1), m.group(2).strip()
        if val in (">-", ">", "|-", "|"):
            buf = []
            i += 1
            while i < len(fm_lines) and (fm_lines[i].startswith(("  ", "\t")) or not fm_lines[i].strip()):
                buf.append(fm_lines[i].strip())
                i += 1
            data[key] = " ".join(x for x in buf if x).strip()
        elif val == "":
            # Nested string-to-string map (e.g., metadata)
            sub = {}
            i += 1
            while i < len(fm_lines) and fm_lines[i].startswith(("  ", "\t")):
                sm = re.match(r"^\s+([a-zA-Z0-9_.-]+):\s*(.*)$", fm_lines[i])
                if not sm:
                    raise ValueError("Invalid nested frontmatter line: {}".format(fm_lines[i]))
                sub[sm.group(1)] = sm.group(2).strip().strip("\"'")
                i += 1
            data[key] = sub
        else:
            data[key] = val.strip("\"'")
            i += 1

    return data, body_lines


def validate_agent_skills_spec(skill_dir):
    """Validate skill_dir against https://agentskills.io/specification."""
    errors = []
    skill_md = os.path.join(skill_dir, "SKILL.md")
    if not os.path.isfile(skill_md):
        return ["Missing required SKILL.md"]

    try:
        fm, body_lines = parse_simple_frontmatter(skill_md)
    except Exception as exc:
        return ["Frontmatter parse error: {}".format(exc)]

    unknown_keys = set(fm.keys()) - ALLOWED_FRONTMATTER_KEYS
    if unknown_keys:
        errors.append("Unknown frontmatter keys (not in agentskills.io spec): {}".format(", ".join(sorted(unknown_keys))))

    name = fm.get("name", "")
    parent_name = os.path.basename(os.path.abspath(skill_dir))
    if not isinstance(name, str) or not (1 <= len(name) <= 64):
        errors.append("name must be 1-64 chars (got {!r})".format(name))
    elif not re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", name):
        errors.append("name must be lowercase alphanumeric + single hyphens only (got {!r})".format(name))
    elif name != parent_name:
        errors.append("name ({!r}) must match parent directory name ({!r})".format(name, parent_name))

    desc = fm.get("description", "")
    if not isinstance(desc, str) or not (1 <= len(desc) <= 1024):
        errors.append("description must be 1-1024 chars (got len={})".format(len(desc) if isinstance(desc, str) else -1))

    compat = fm.get("compatibility", "")
    if compat and (not isinstance(compat, str) or len(compat) > 500):
        errors.append("compatibility must be <= 500 chars")

    meta = fm.get("metadata")
    if meta is not None and not (isinstance(meta, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in meta.items())):
        errors.append("metadata must be a string-to-string mapping")

    if len(body_lines) > 500:
        errors.append("SKILL.md body exceeds recommended 500-line limit ({} lines)".format(len(body_lines)))

    # Verify relative file links inside SKILL.md resolve inside skill_dir
    body_text = "\n".join(body_lines)
    for rel in re.findall(r"\]\((?!https?://|#|mailto:)(?:\./)?([^)\s]+)\)", body_text):
        target = os.path.join(skill_dir, rel.replace("/", os.sep))
        if not os.path.exists(target):
            errors.append("Broken relative reference in SKILL.md: {}".format(rel))

    # Portability: no machine-specific absolute paths in SKILL.md body
    if re.search(r"(?<![\w/])(?:[A-Za-z]:\\Users\\|/Users/[^/\s]+/|/home/[^/\s]+/)", body_text):
        errors.append("SKILL.md contains machine-specific absolute paths")

    # Every scripts/*.py referenced in SKILL.md must exist
    for script in set(re.findall(r"scripts/[\w.-]+\.py", body_text)):
        if not os.path.isfile(os.path.join(skill_dir, *script.split("/"))):
            errors.append("SKILL.md references missing script: {}".format(script))

    return errors


def verify_install(skill_dir):
    spec_errors = validate_agent_skills_spec(skill_dir)
    if spec_errors:
        print("[FAIL] agentskills.io spec validation failed for {}:".format(skill_dir))
        for e in spec_errors:
            print("  - {}".format(e))
        return False

    required = [
        "SKILL.md",
        os.path.join("assets", "footer-qr.png"),
        os.path.join("scripts", "fetch_rss.py"),
        os.path.join("scripts", "fetch_trendradar_topics.py"),
        os.path.join("scripts", "calibrate_style_profile.py"),
        os.path.join("scripts", "check_ai_taste.py"),
        os.path.join("scripts", "render_wechat_article.py"),
        os.path.join("scripts", "publish_wechat_draft.py"),
        os.path.join("references", "trendradar-guide.md"),
        os.path.join("references", "writing-style-dna.md"),
        os.path.join("references", "style-examples.md"),
        os.path.join("references", "anti-ai-checklist.md"),
        os.path.join("references", "de-ai-rewrite-pipeline.md"),
        os.path.join("references", "wechat-style-tokens.md"),
        os.path.join("references", "wechat-publish-and-calibration.md"),
        os.path.join("references", "examples", "example-spec.json"),
    ]
    missing = [rel for rel in required if not os.path.isfile(os.path.join(skill_dir, rel))]
    if missing:
        print("[FAIL] Missing files in {}: {}".format(skill_dir, ", ".join(missing)))
        return False

    # Smoke-test self-contained scripts from the installed path
    example = os.path.join(skill_dir, "references", "examples", "example-spec.json")
    checker = os.path.join(skill_dir, "scripts", "check_ai_taste.py")
    r = subprocess.run([sys.executable, checker, "--input", example], capture_output=True, text=True)
    if r.returncode != 0:
        print("[FAIL] Smoke check failed in {}:\n{}\n{}".format(skill_dir, r.stdout, r.stderr))
        return False

    # Smoke-test sibling import of fetch_rss inside fetch_trendradar_topics.py
    fetcher = os.path.join(skill_dir, "scripts", "fetch_trendradar_topics.py")
    r2 = subprocess.run([sys.executable, fetcher, "--help"], capture_output=True, text=True)
    if r2.returncode != 0:
        print("[FAIL] Fetcher help failed in {}:\n{}".format(skill_dir, r2.stderr))
        return False

    # Smoke-test WeChat HTML renderer (spec JSON + tag-whitelist compliance)
    renderer = os.path.join(skill_dir, "scripts", "render_wechat_article.py")
    with tempfile.TemporaryDirectory() as tmpdir:
        out_html = os.path.join(tmpdir, "smoke.html")
        r3 = subprocess.run(
            [sys.executable, renderer, "--spec", example, "--output", out_html, "--no-header", "--link-footnotes"],
            capture_output=True, text=True,
        )
        if r3.returncode != 0 or not os.path.isfile(out_html):
            print("[FAIL] Renderer smoke check failed in {}:\n{}\n{}".format(skill_dir, r3.stdout, r3.stderr))
            return False
        with open(out_html, "r", encoding="utf-8") as hf:
            html_body = hf.read()
        if "<style" in html_body.lower() or "data:image/png;base64," not in html_body:
            print("[FAIL] Rendered HTML failed inline-style or QR embed check")
            return False
        js_m = re.search(r'<div id="js_content"[^>]*>(.*)</div>\s*</div>\s*</body>', html_body, flags=re.DOTALL)
        if not js_m or "<div" in js_m.group(1).lower():
            print("[FAIL] Rendered #js_content contains forbidden inner <div> tags")
            return False

        # Smoke-test optional corpus calibrator + check_ai_taste --profile
        calibrator = os.path.join(skill_dir, "scripts", "calibrate_style_profile.py")
        prof_json = os.path.join(tmpdir, "profile.json")
        r4 = subprocess.run(
            [sys.executable, calibrator, "--inputs", out_html, "--output", prof_json],
            capture_output=True, text=True,
        )
        if r4.returncode != 0 or not os.path.isfile(prof_json):
            print("[FAIL] Calibrator smoke check failed in {}:\n{}\n{}".format(skill_dir, r4.stdout, r4.stderr))
            return False
        r5 = subprocess.run(
            [sys.executable, checker, "--input", example, "--profile", prof_json],
            capture_output=True, text=True,
        )
        if r5.returncode != 0:
            print("[FAIL] Profiled anti-AI check failed:\n{}\n{}".format(r5.stdout, r5.stderr))
            return False

        # Smoke-test optional WeChat Draft Box publisher (--dry-run offline check)
        publisher = os.path.join(skill_dir, "scripts", "publish_wechat_draft.py")
        r6 = subprocess.run(
            [sys.executable, publisher, "--spec", example, "--dry-run"],
            capture_output=True, text=True,
        )
        if r6.returncode != 0 or '"inline_base64_images_to_upload": 1' not in r6.stdout:
            print("[FAIL] Publisher dry-run smoke check failed:\n{}\n{}".format(r6.stdout, r6.stderr))
            return False

    # Run repo regression test suite (positive human vs negative paraphrase/templated drafts) when validating source repo
    reg_runner = os.path.join(REPO_ROOT, "tests", "run_regression.py")
    if os.path.abspath(skill_dir) == os.path.abspath(SOURCE_SKILL_DIR) and os.path.isfile(reg_runner):
        r7 = subprocess.run([sys.executable, reg_runner], capture_output=True, text=True)
        if r7.returncode != 0:
            print("[FAIL] Anti-AI regression suite failed:\n{}\n{}".format(r7.stdout, r7.stderr))
            return False

    print("[PASS] Verified agentskills.io compliance & standalone scripts at {}".format(skill_dir))
    return True


def main():
    ap = argparse.ArgumentParser(description="Install/validate the wechat-content-pipeline Agent Skill (agentskills.io).")
    ap.add_argument("--agent", "--target", dest="agents", action="append", default=[],
                    help="Agent id (repeatable). See --list-agents. Default: universal")
    ap.add_argument("--all", action="store_true", help="Install for every known agent directory")
    ap.add_argument("--scope", choices=["global", "project"], default="global",
                    help="global = user-wide (default); project = inside --project-dir")
    ap.add_argument("--project-dir", default=".", help="Project root for --scope project (default: cwd)")
    ap.add_argument("--dir", default="", help="Install into a custom skills root directory")
    ap.add_argument("--list-agents", action="store_true", help="Show supported agents and paths")
    ap.add_argument("--uninstall", action="store_true", help="Remove the installed skill")
    ap.add_argument("--verify", action="store_true", help="Run spec + smoke checks after install")
    ap.add_argument("--validate-only", action="store_true", help="Validate source skill against agentskills.io spec")
    ap.add_argument("--dry-run", action="store_true", help="Preview target paths without modifying files")
    args = ap.parse_args()

    if args.list_agents:
        print("{:<16} {:<22} {:<28} {}".format("agent-id", "project dir", "global dir", "agents"))
        for aid, (names, proj, glob_path) in AGENTS.items():
            print("{:<16} {:<22} {:<28} {}".format(aid, proj, glob_path, names))
        return

    if not os.path.isfile(os.path.join(SOURCE_SKILL_DIR, "SKILL.md")):
        sys.stderr.write("[ERR] Source skill not found at {}\n".format(SOURCE_SKILL_DIR))
        sys.exit(1)

    if args.validate_only:
        sys.exit(0 if verify_install(SOURCE_SKILL_DIR) else 1)

    if args.dir:
        roots = [os.path.abspath(args.dir)]
    else:
        ids = list(AGENTS.keys()) if args.all else (args.agents or ["universal"])
        roots = []
        for raw in ids:
            aid = AGENT_ALIASES.get(raw, raw)
            if aid not in AGENTS:
                sys.stderr.write("[ERR] Unknown agent '{}'. Run --list-agents.\n".format(raw))
                sys.exit(2)
            root = resolve_root(aid, args.scope, args.project_dir)
            if root not in roots:
                roots.append(root)

    ok = True
    for root in roots:
        if args.uninstall:
            uninstall_from(root, dry_run=args.dry_run)
        else:
            installed_dir = install_to(root, dry_run=args.dry_run)
            if args.verify and not args.dry_run:
                ok = verify_install(installed_dir) and ok

    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
