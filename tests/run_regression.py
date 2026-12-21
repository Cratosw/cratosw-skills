#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Regression test runner for `check_ai_taste.py` (v1.4.0).
Asserts that:
  - Every negative_*.md fixture (paraphrase-heavy / templated AI draft) scores > 20 and FAILS.
  - Every positive_*.md fixture (genuine hands-on human draft) scores <= 20 and PASSES.

Python 3.8+ standard library only.
"""

import glob
import json
import os
import subprocess
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHECKER = os.path.join(REPO_ROOT, "skills", "wechat-content-pipeline", "scripts", "check_ai_taste.py")
FIXTURE_DIR = os.path.join(REPO_ROOT, "tests", "regression")


def run_case(path, mode="hands-on"):
    r = subprocess.run(
        [sys.executable, CHECKER, "--input", path, "--mode", mode, "--json", "--no-fail"],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError("check_ai_taste.py crashed on {}: {}".format(path, r.stderr))
    return json.loads(r.stdout)


def main():
    negatives = sorted(glob.glob(os.path.join(FIXTURE_DIR, "negative_*.md")))
    positives_hands_on = sorted(glob.glob(os.path.join(FIXTURE_DIR, "positive_human_*.md")))
    positives_digest = sorted(glob.glob(os.path.join(FIXTURE_DIR, "positive_digest_*.md")))
    if not negatives or not positives_hands_on:
        sys.stderr.write("[FAIL] Missing negative_*.md or positive_human_*.md fixtures in {}\n".format(FIXTURE_DIR))
        sys.exit(1)

    failures = []
    for p in negatives:
        res = run_case(p, mode="hands-on")
        name = os.path.basename(p)
        score = res["ai_taste_score"]
        passed = res["passed"]
        ok = (score > 20) and (not passed)
        tag = "OK" if ok else "FAIL"
        print("[{}] NEG-HO {:<32} score={:>3}/100  passed={}  first_hand={}  attr={:.0f}%  comp={}".format(
            tag, name, score, passed,
            res["evidence"]["first_hand"],
            res["attribution"]["ratio"] * 100,
            res["components"]["count"],
        ))
        if not ok:
            failures.append("{} expected score>20 & passed=False, got score={} passed={}".format(name, score, passed))

    for p in positives_hands_on:
        res = run_case(p, mode="hands-on")
        name = os.path.basename(p)
        score = res["ai_taste_score"]
        passed = res["passed"]
        ok = (score <= 20) and passed
        tag = "OK" if ok else "FAIL"
        print("[{}] POS-HO {:<32} score={:>3}/100  passed={}  first_hand={}  attr={:.0f}%  comp={}".format(
            tag, name, score, passed,
            res["evidence"]["first_hand"],
            res["attribution"]["ratio"] * 100,
            res["components"]["count"],
        ))
        if not ok:
            failures.append("{} expected score<=20 & passed=True, got score={} passed={}".format(name, score, passed))

    for p in positives_digest:
        name = os.path.basename(p)
        # Must PASS in digest mode, and MUST be blocked in hands-on mode (0 first-hand details)
        res_d = run_case(p, mode="digest")
        res_h = run_case(p, mode="hands-on")
        ok = (res_d["ai_taste_score"] <= 20) and res_d["passed"] and (not res_h["passed"])
        tag = "OK" if ok else "FAIL"
        print("[{}] POS-DG {:<32} digest={:>2}/100({})  hands-on={:>2}/100({})  judge={}  comp={}".format(
            tag, name, res_d["ai_taste_score"], res_d["passed"],
            res_h["ai_taste_score"], res_h["passed"],
            res_d["attribution"]["judgment_sentences"],
            res_d["components"]["count"],
        ))
        if not ok:
            failures.append("{} expected digest PASS & hands-on FAIL, got digest={}({}) hands-on={}({})".format(
                name, res_d["ai_taste_score"], res_d["passed"], res_h["ai_taste_score"], res_h["passed"]
            ))

    if failures:
        sys.stderr.write("\n[FAIL] Regression suite failed:\n")
        for f in failures:
            sys.stderr.write("  - {}\n".format(f))
        sys.exit(1)

    total = len(negatives) + len(positives_hands_on) + len(positives_digest)
    print("\n[PASS] All {} regression cases ({} negative, {} hands-on positive, {} digest positive) passed.".format(
        total, len(negatives), len(positives_hands_on), len(positives_digest)
    ))


if __name__ == "__main__":
    main()
