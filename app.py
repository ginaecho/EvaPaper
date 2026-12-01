#!/usr/bin/env python3
"""Local app for building a new research site by interview.

Run it on your own machine and it opens a page in your browser:

    python app.py

The page asks which LLM to use (a CLI you are logged in to, or your own API key
and endpoint), interviews you about the research area in at most 30 steps,
shows the resulting configuration for review, creates the site folder under
``sites/``, and can run the first scout. It listens on localhost only. An API
key you type is kept in memory for this run and is never written to disk.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_ROOT / "EvaPaper" / "scripts"))

import build_app_page  # noqa: E402
import interview  # noqa: E402
import llm  # noqa: E402
import new_site  # noqa: E402
import run_pipeline  # noqa: E402
import site_config  # noqa: E402

REGISTRY = site_config.SITES_DIR.parent / "registry" / "sites.json"
MAX_BODY = 1_000_000

STATE = {"session": None, "runs": {}}
LOCK = threading.Lock()


def list_sites() -> list[dict]:
    sites = []
    if site_config.SITES_DIR.is_dir():
        for folder in sorted(site_config.SITES_DIR.iterdir()):
            config = folder / "site.json"
            if config.is_file():
                data = json.loads(config.read_text(encoding="utf-8"))
                sites.append({
                    "slug": data.get("slug", folder.name), "name": data.get("name", folder.name),
                    "headline": data.get("headline", ""),
                    "built": (folder / data.get("files", {}).get("dashboard", "dashboard.html")).is_file(),
                })
    return sites


def register(config: dict) -> None:
    """List a new site in the local registry so the hub page includes it."""
    entries = json.loads(REGISTRY.read_text(encoding="utf-8")) if REGISTRY.is_file() else []
    if any(entry.get("slug") == config["slug"] for entry in entries):
        return
    entries.append({
        "slug": config["slug"], "name": config["name"],
        "index": f"sites/{config['slug']}/data/site_index.json",
        "path": f"sites/{config['slug']}/",
    })
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY.write_text(json.dumps(entries, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def public_session(session: dict) -> dict:
    return {
        "step": session["step"], "max_steps": interview.MAX_STEPS, "complete": session["complete"],
        "transcript": session["transcript"], "draft": session["draft"],
    }


def start(body: dict) -> dict:
    if not body.get("consent"):
        raise ValueError("Accept the public-site terms to continue.")
    provider = body.get("provider", "")
    if provider not in llm.PROVIDERS:
        raise ValueError("Choose how to reach an LLM.")
    if provider in llm.CLI_BINARIES and not llm.available_providers()[provider]:
        raise ValueError(f"The `{llm.CLI_BINARIES[provider]}` command was not found on this machine.")
    chosen = {
        "provider": provider,
        "model": (body.get("model") or "").strip() or llm.DEFAULT_MODELS.get(provider, ""),
        "endpoint": (body.get("endpoint") or "").strip(),
    }
    if provider == "azure-cli" and (not chosen["endpoint"] or not chosen["model"]):
        raise ValueError("An Azure endpoint and a deployment name are needed.")
    if provider == "openai-compatible":
        if not chosen["endpoint"] or not chosen["model"]:
            raise ValueError("An endpoint and a model name are needed for your own API key.")
        # Held in this process only, so the engine's child processes can use it.
        os.environ["EVAPAPER_LLM_API_KEY"] = body.get("api_key") or ""
    session = interview.new_session(chosen)
    STATE["session"] = session
    return public_session(session)


def reply(body: dict) -> dict:
    session = STATE["session"]
    if session is None:
        raise ValueError("Start the interview first.")
    interview.answer(session, str(body.get("text", "")), finish=bool(body.get("finish")))
    result = public_session(session)
    if session["complete"]:
        try:
            result["config"] = interview.to_site_config(session["draft"], session["chosen"])
        except ValueError as exc:
            result["config_error"] = str(exc)
    return result


def create(body: dict) -> dict:
    session = STATE["session"]
    if session is None:
        raise ValueError("Start the interview first.")
    config = body.get("config")
    if not isinstance(config, dict):
        config = interview.to_site_config(session["draft"], session["chosen"])
    root = new_site.create_site(config, consent=True)
    register(config)
    return {"slug": config["slug"], "path": str(root.relative_to(REPO_ROOT)) if root.is_relative_to(REPO_ROOT) else str(root)}


def start_run(body: dict) -> dict:
    slug = str(body.get("slug", ""))
    root = site_config.SITES_DIR / slug
    if not site_config.SLUG.fullmatch(slug) or not (root / "site.json").is_file():
        raise ValueError("Unknown site.")
    with LOCK:
        run = STATE["runs"].get(slug)
        if run and run["status"] == "running":
            return {"status": "running"}
        run = STATE["runs"][slug] = {"status": "running", "log": [], "failed": []}

    def work() -> None:
        env = {}
        chosen = (STATE["session"] or {}).get("chosen") or {}
        for key, name in (("provider", "EVAPAPER_LLM_PROVIDER"), ("model", "EVAPAPER_LLM_MODEL"), ("endpoint", "EVAPAPER_LLM_ENDPOINT")):
            if chosen.get(key):
                env[name] = chosen[key]
        os.environ.update(env)
        try:
            run["failed"] = run_pipeline.run(str(root), log=run["log"].append)
            run["status"] = "done"
        except Exception as exc:  # the log is the user's only view of the run
            run["log"].append(f"Stopped: {exc}")
            run["status"] = "failed"

    threading.Thread(target=work, daemon=True).start()
    return {"status": "running"}


def run_status(slug: str) -> dict:
    run = STATE["runs"].get(slug)
    if not run:
        return {"status": "idle", "log": []}
    config = json.loads((site_config.SITES_DIR / slug / "site.json").read_text(encoding="utf-8"))
    return {
        "status": run["status"], "log": run["log"][-400:], "failed": run["failed"],
        "dashboard": f"/sites/{slug}/{config['files']['dashboard']}",
    }


ROUTES = {"/api/start": start, "/api/answer": reply, "/api/create": create, "/api/run": start_run}


class Handler(BaseHTTPRequestHandler):
    server_version = "EvaPaperApp/1"

    def log_message(self, *_args) -> None:  # keep the terminal quiet
        pass

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: dict) -> None:
        self._send(status, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

    def _local(self) -> bool:
        # Refuse requests that reach the server under another host name (DNS rebinding).
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self) -> None:  # noqa: N802
        if not self._local():
            return self._json(403, {"error": "local use only"})
        path = self.path.split("?")[0]
        if path == "/":
            page = build_app_page.render_page("local", new_site.HUB_URL)
            return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
        if path == "/api/state":
            return self._json(200, {
                "providers": llm.available_providers(), "default_models": llm.DEFAULT_MODELS,
                "sites": list_sites(), "terms": new_site.CONSENT_TEXT, "max_steps": interview.MAX_STEPS,
            })
        if path.startswith("/api/run/"):
            return self._json(200, run_status(path.rsplit("/", 1)[-1]))
        if path.startswith("/sites/"):
            target = (site_config.SITES_DIR / path[len("/sites/"):]).resolve()
            if target.is_file() and target.suffix == ".html" and site_config.SITES_DIR in target.parents:
                return self._send(200, target.read_bytes(), "text/html; charset=utf-8")
        self._json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._local():
            return self._json(403, {"error": "local use only"})
        handler = ROUTES.get(self.path)
        if handler is None:
            return self._json(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self._json(413, {"error": "request too large"})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            self._json(200, handler(body))
        except (ValueError, FileExistsError, RuntimeError) as exc:
            self._json(400, {"error": str(exc)})


def serve(port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a new research site by interview")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="Do not open a browser window")
    args = parser.parse_args()
    server = serve(args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Research site builder running at {url} (Ctrl+C to stop)")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
