#!/usr/bin/env python3
"""Run the whole engine for one site: scout, metadata, classify, analyse, build.

Each step is a separate process so one site's configuration never leaks into
another, and a failed LLM step does not stop the site from being built.

Usage:
    python scripts/run_pipeline.py --site my-topic            # full run
    python scripts/run_pipeline.py --site my-topic --no-scout # rebuild only
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent

# (script, arguments, required): a failed optional step is reported and skipped.
STEPS = (
    ("daily_scout.py", ["--from-year", "{from_year}"], True),
    ("paper_metadata.py", [], False),
    ("classify_papers.py", [], False),
    ("gap_analysis.py", [], False),
    ("paper_corpus.py", [], True),
    ("governance_dashboard.py", [], True),
)
LLM_STEPS = {"classify_papers.py", "gap_analysis.py"}


def run(site: str, scout: bool = True, llm: bool = True, log=print) -> list[str]:
    """Run the steps in order. Returns the names of optional steps that failed."""
    env = dict(os.environ)
    if site:
        env["EVAPAPER_SITE"] = site
    from_year = str(datetime.now(timezone.utc).year - 1)
    failed = []
    setup = subprocess.run(
        [sys.executable, "-c",
         "import new_site, site_config; made = new_site.ensure_files(site_config.SITE_ROOT, site_config.SITE); "
         "print('created ' + ', '.join(made)) if made else None"],
        env=env, cwd=SCRIPTS, capture_output=True, text=True,
    )
    if setup.returncode != 0:
        raise RuntimeError(f"the site could not be loaded: {setup.stderr.strip()[-400:]}")
    if setup.stdout.strip():
        log(setup.stdout.strip())
    for script, arguments, required in STEPS:
        if script == "daily_scout.py" and not scout:
            continue
        if script in LLM_STEPS and not llm:
            continue
        command = [sys.executable, str(SCRIPTS / script), *[a.format(from_year=from_year) for a in arguments]]
        log(f"== {script}")
        process = subprocess.Popen(
            command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=SCRIPTS.parent,
        )
        for line in process.stdout:
            log(line.rstrip())
        if process.wait() != 0:
            if required:
                raise RuntimeError(f"{script} failed with exit code {process.returncode}")
            failed.append(script)
            log(f"!! {script} failed; continuing without it")
    return failed


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the engine for one site")
    parser.add_argument("--site", default="", help="Folder name under sites/, or a path; default is the original site")
    parser.add_argument("--no-scout", action="store_true", help="Skip paper discovery")
    parser.add_argument("--no-llm", action="store_true", help="Skip classification and gap analysis")
    args = parser.parse_args()
    try:
        failed = run(args.site, scout=not args.no_scout, llm=not args.no_llm)
    except RuntimeError as exc:
        print(f"Pipeline stopped: {exc}", file=sys.stderr)
        return 1
    if failed:
        print(f"Finished with skipped steps: {', '.join(failed)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
