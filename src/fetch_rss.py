#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Compatibility entry point for src/fetch_rss.py.
The canonical self-contained implementation lives inside the skill at:
  skills/wechat-content-pipeline/scripts/fetch_rss.py
"""

import os
import sys

_SKILL_SCRIPTS = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "skills", "wechat-content-pipeline", "scripts")
)
if _SKILL_SCRIPTS not in sys.path:
    sys.path.insert(0, _SKILL_SCRIPTS)

from fetch_rss import TECH_RSS_FEEDS, fetch_all_rss, fetch_single_feed, main  # noqa: E402, F401

if __name__ == "__main__":
    main()
