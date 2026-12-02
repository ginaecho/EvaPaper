#!/usr/bin/env python3
"""Update and stage every site kept under ``sites/`` in this repository.

One repository can hold many research sites. Each is published in its own
folder, ``/sites/<name>/``, next to the hub page that links them. This script
goes through the sites, runs the engine for those that are due, and stages each
site's public files.

Modes:
    rebuild    rebuild the dashboards from the data already stored; no scout, no LLM
    analyse    no scout, but classify papers still waiting and refresh a stale gap analysis
    scheduled  a timed run: scout and analyse the sites whose schedule is due today
    full       scout and analyse every site now
    new        scout and analyse only sites that have never been built, and list
               them in the registry (used right after a site is created)

Usage:
    python scripts/publish_sites.py --mode scheduled --output ../site/sites
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import new_site  # noqa: E402
import run_pipeline  # noqa: E402
import site_config  # noqa: E402

SCRIPTS = Path(__file__).resolve().parent
MODES = ("rebuild", "analyse", "scheduled", "full", "new")


def list_sites(sites_dir: Path) -> list[dict]:
    """Every folder under ``sites_dir`` that holds a valid ``site.json``."""
    found = []
    if not sites_dir.is_dir():
        return found
    for folder in sorted(sites_dir.iterdir()):
        path = folder / "site.json"
        if not path.is_file():
            continue
        try:
            config = site_config.normalise(json.loads(path.read_text(encoding="utf-8")))
            site_config.validate(config)
        except (ValueError, KeyError, TypeError) as exc:
            print(f"[sites] {folder.name}: skipped, its site.json is not usable ({exc})", file=sys.stderr)
            continue
        if config["slug"] != folder.name:
            print(f"[sites] {folder.name}: skipped, the folder name must match the slug {config['slug']!r}", file=sys.stderr)
            continue
        found.append({"slug": folder.name, "root": folder, "config": config})
    return found


def is_built(site: dict) -> bool:
    return (site["root"] / site["config"]["files"]["dashboard"]).is_file()


def plan(site: dict, mode: str, now: datetime, every_day: bool = False) -> tuple[bool, bool]:
    """Whether to scout and whether to use the LLM for one site in this run."""
    if mode == "full":
        return True, True
    if mode == "analyse":
        return False, True
    if mode == "new":
        fresh = not is_built(site)
        return fresh, fresh
    if mode == "scheduled":
        schedule = site["config"].get("budget", {}).get("schedule", "daily")
        # A host can decide that every site it lists is scouted daily, whatever
        # schedule the site itself asked for.
        due = every_day or schedule == "daily" or (schedule == "weekly" and now.isoweekday() == 1)
        # The backup timed run must not repeat a scout that already ran today.
        today = site["root"] / "data" / "daily_scouts" / f"scout_{now.date().isoformat()}.json"
        due = due and not today.is_file()
        return due, due
    return False, False


def stage(site: dict, output: Path) -> None:
    """Copy one site's public files into ``output/<slug>``."""
    target = output / site["slug"]
    if target.exists():
        shutil.rmtree(target)
    env = {**os.environ, "EVAPAPER_SITE": str(site["root"])}
    done = subprocess.run(
        [sys.executable, str(SCRIPTS / "build_site.py"), "--output", str(target)],
        env=env, cwd=SCRIPTS, capture_output=True, text=True,
    )
    if done.returncode != 0:
        raise RuntimeError(f"could not stage the site: {done.stderr.strip()[-400:]}")
    # Hosting settings belong to the root of the published folder only.
    (target / "staticwebapp.config.json").unlink(missing_ok=True)


def publish(
    sites_dir: Path,
    output: Path | None,
    mode: str = "rebuild",
    skip: frozenset[str] | set[str] = frozenset(),
    registry: Path | None = None,
    now: datetime | None = None,
    log=print,
    every_day: bool = False,
) -> dict:
    """Run and stage the sites. Returns what happened to each, keyed by slug."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    now = now or datetime.now(timezone.utc)
    results: dict[str, str] = {}
    for site in list_sites(sites_dir):
        slug = site["slug"]
        if slug in skip:
            continue
        scout, use_llm = plan(site, mode, now, every_day)
        if mode == "new" and not scout and output is None:
            continue  # built before, and nothing to stage
        log(f"\n#### {slug}: " + ("scout and analyse" if scout else "analyse" if use_llm else "rebuild"))
        try:
            try:
                failed = run_pipeline.run(str(site["root"]), scout=scout, llm=use_llm, log=log)
                results[slug] = "updated" if scout else "analysed" if use_llm else "rebuilt"
            except RuntimeError as exc:
                if not scout:
                    raise
                # A scout that fails (an index is down) still leaves the stored papers to publish.
                log(f"!! {slug}: {exc}; rebuilding from the papers already stored")
                failed = run_pipeline.run(str(site["root"]), scout=False, llm=use_llm, log=log)
                results[slug] = "rebuilt, the scout failed"
            if failed:
                results[slug] += f" (skipped: {', '.join(failed)})"
        except RuntimeError as exc:
            # One site that cannot be updated must not take the others offline.
            log(f"!! {slug}: {exc}")
            results[slug] = f"failed: {exc}"
        if mode == "new" and is_built(site):
            new_site.register(site["config"], registry)
        if output is not None and is_built(site):
            try:
                stage(site, output)
            except RuntimeError as exc:
                log(f"!! {slug}: {exc}")
                results[slug] = f"failed: {exc}"
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Update and stage every site under sites/")
    parser.add_argument("--mode", choices=MODES, default="rebuild")
    parser.add_argument("--output", type=Path, help="Folder that receives one sub-folder per site")
    parser.add_argument("--sites-dir", type=Path, default=site_config.SITES_DIR)
    parser.add_argument("--every-day", action="store_true",
                        help="In a timed run, scout every site daily whatever schedule it asked for")
    parser.add_argument("--skip", default="", help="Comma-separated site names to leave alone")
    args = parser.parse_args()
    skip = {name.strip() for name in args.skip.split(",") if name.strip()}
    output = args.output.resolve() if args.output else None
    results = publish(args.sites_dir.resolve(), output, args.mode, skip, every_day=args.every_day)
    print("\n[sites] " + (", ".join(f"{slug}: {state}" for slug, state in results.items()) or "no sites to update"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
