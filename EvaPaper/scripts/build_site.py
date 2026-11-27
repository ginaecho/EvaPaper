#!/usr/bin/env python3
"""Stage only the public research deliverables for Azure Static Web Apps."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from workspace_config import DEFAULT_WORKSPACE


PUBLIC_FILES = (
    "governance-dashboard.html",
    "ai-agent-governance-research.html",
    "AI_Agent_Governance_Three_Layer_Stack_and_Papers.md",
    "Agent_Governance_Three_Questions_Synthesis.md",
)


def build_site(source: Path, output: Path) -> None:
    for name in PUBLIC_FILES:
        if not (source / name).is_file():
            raise FileNotFoundError(source / name)
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f"Use an empty site output directory: {output}")
    output.mkdir(parents=True, exist_ok=True)
    for name in PUBLIC_FILES:
        shutil.copyfile(source / name, output / name)
    shutil.copyfile(source / "governance-dashboard.html", output / "index.html")
    config = {
        "globalHeaders": {"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"},
        "mimeTypes": {".md": "text/plain; charset=utf-8"},
    }
    (output / "staticwebapp.config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_WORKSPACE.root.parent / "site")
    args = parser.parse_args()
    build_site(DEFAULT_WORKSPACE.root, args.output)
    print(f"Public site staged at {args.output}")
