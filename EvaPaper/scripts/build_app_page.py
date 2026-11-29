#!/usr/bin/env python3
"""Render the site-builder page, for hosting or for the local app.

The page is one HTML file. Hosted (``--output``), it runs the interview inside
the visitor's browser with their own API key, so it needs no server. Served by
``app.py`` on a person's own computer, it talks to that local program instead,
which also offers the command-line subscriptions.

Usage:
    python scripts/build_app_page.py --output ../site/build
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import interview  # noqa: E402

TEMPLATE = Path(__file__).resolve().parents[1] / "app" / "index.html"


def render_page(mode: str, home: str) -> str:
    """``mode`` is "hosted" or "local"; ``home`` is where the header link leads."""
    if mode not in ("hosted", "local"):
        raise ValueError("mode must be 'hosted' or 'local'")
    spec = json.dumps(interview.spec(), ensure_ascii=True).replace("</", "<\\/")
    page = TEMPLATE.read_text(encoding="utf-8")
    return page.replace("__SPEC__", spec).replace("__MODE__", mode).replace("__HOME__", home)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the hosted site-builder page")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--home", default="../hub/", help="Link behind 'Research knowledge net' in the header")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "index.html").write_text(render_page("hosted", args.home), encoding="utf-8")
    print(f"[builder] hosted page written to {args.output / 'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
