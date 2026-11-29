#!/usr/bin/env python3
"""Create the folder for a new research site from a site configuration.

A site is a folder under ``sites/`` holding ``site.json`` plus the files the
engine fills in: a report, a scout log and a ``data`` folder. The interview app
(``python app.py``) builds the configuration and calls this; it can also be run
directly on a hand-written ``site.json``.

Usage:
    python scripts/new_site.py path/to/site.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import site_config  # noqa: E402

# The shared knowledge net that every site links back to.
HUB_URL = "https://lemon-sea-0de281603.4.azurestaticapps.net/hub/"
CONSENT_TEXT = (
    "This site is public. Its topics, paper list and LLM-written analysis are published, and it is "
    "listed in the shared knowledge net so other sites can link to it. API keys and login tokens "
    "stay on the machine that runs the engine and are never written to the site."
)


def create_site(config: dict, sites_dir: Path | None = None, consent: bool = False) -> Path:
    """Validate ``config`` and write a new site folder. Returns the folder."""
    if not consent:
        raise ValueError("a site can only be created after the public-site terms are accepted")
    site_config.validate(config)
    sites_dir = sites_dir or site_config.SITES_DIR
    root = sites_dir / config["slug"]
    if root.exists():
        raise FileExistsError(f"a site named {config['slug']!r} already exists at {root}")
    config = site_config.normalise(config)
    today = datetime.now(timezone.utc).date().isoformat()
    config["created"] = today
    config["consent"] = {"accepted": True, "date": today, "terms": CONSENT_TEXT}
    config["publish"].setdefault("hub_url", HUB_URL)

    files = config["files"]
    (root / "data" / "daily_scouts").mkdir(parents=True)
    (root / files["scout_log"]).parent.mkdir(parents=True, exist_ok=True)
    (root / "site.json").write_text(json.dumps(config, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (root / files["report"]).write_text(
        f"# {config['name']}\n\n{config['headline']}\n\nScope: {config['scope']}.\n\n"
        "#### Scout History (newest first)\n\n",
        encoding="utf-8",
    )
    (root / files["scout_log"]).write_text(
        f"# {config['name']} scout log\n# Created: {today}\n"
        "# Format: each entry includes its discovery date (Found: YYYYMMDD)\n\n",
        encoding="utf-8",
    )
    return root


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a new research site folder")
    parser.add_argument("config", type=Path, help="Path to a site.json")
    parser.add_argument("--accept-public-terms", action="store_true", help=CONSENT_TEXT)
    args = parser.parse_args()
    try:
        root = create_site(json.loads(args.config.read_text(encoding="utf-8")), consent=args.accept_public_terms)
    except (ValueError, FileExistsError) as exc:
        print(f"Could not create the site: {exc}", file=sys.stderr)
        return 1
    print(f"Created {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
