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


def run_case(path):
    r = subprocess.run(
        [sys.executable, CHECKER, "--input", path, "--json", "--no-fail"],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError("check_ai_taste.py crashed on {}: {}".format(path, r.stderr))
    return json.loads(r.stdout)


def main():
    negatives = sorted(glob.glob(os.path.join(FIXTURE_DIR, "negative_*.md")))
    positives = sorted(glob.glob(os.path.join(FIXTURE_DIR, "positive_*.md")))
    if not negatives or not positives:
        sys.stderr.write("[FAIL] Missing negative_*.md or positive_*.md fixtures in {}\n".format(FIXTURE_DIR))
        sys.exit(1)

    failures = []
    for p in negatives:
        res = run_case(p)
        name = os.path.basename(p)
        score = res["ai_taste_score"]
        passed = res["passed"]
        ok = (score > 20) and (not passed)
        tag = "OK" if ok else "FAIL"
        print("[{}] NEG {:<34} score={:>3}/100  passed={}  first_hand={}  attr={:.0f}%  comp={}".format(
            tag, name, score, passed,
            res["evidence"]["first_hand"],
            res["attribution"]["ratio"] * 100,
            res["components"]["count"],
        ))
        if not ok:
            failures.append("{} expected score>20 & passed=False, got score={} passed={}".format(name, score, passed))

    for p in positives:
        res = run_case(p)
        name = os.path.basename(p)
        score = res["ai_taste_score"]
        passed = res["passed"]
        ok = (score <= 20) and passed
        tag = "OK" if ok else "FAIL"
        print("[{}] POS {:<34} score={:>3}/100  passed={}  first_hand={}  attr={:.0f}%  comp={}".format(
            tag, name, score, passed,
            res["evidence"]["first_hand"],
            res["attribution"]["ratio"] * 100,
            res["components"]["count"],
        ))
        if not ok:
            failures.append("{} expected score<=20 & passed=True, got score={} passed={}".format(name, score, passed))

    if failures:
        sys.stderr.write("\n[FAIL] Regression suite failed:\n")
        for f in failures:
            sys.stderr.write("  - {}\n".format(f))
        sys.exit(1)

    print("\n[PASS] All {} regression cases ({} negative, {} positive) passed.".format(
        len(negatives) + len(positives), len(negatives), len(positives)
    ))


if __name__ == "__main__":
    main()
