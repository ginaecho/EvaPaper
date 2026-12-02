import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE / "scripts"))
sys.path.insert(0, str(ENGINE.parent))

import build_hub
import interview
import llm
import new_site
import publish_sites
import site_config
import site_from_brief


def config(slug="demo-topic", axis=False):
    data = {
        "slug": slug, "name": slug, "headline": "Demo topic.", "scope": "a demo research area",
        "topics": [
            {"id": "alpha", "label": "Alpha work", "definition": "Papers about alpha.", "keywords": ["alpha"]},
            {"id": "beta", "label": "Beta work", "definition": "Papers about beta.", "keywords": ["beta"]},
        ],
        "scout": {"queries": ["alpha beta"]},
    }
    if axis:
        data["axis"] = {"name": "Stages", "item": "Stage", "values": [{"label": "Early"}, {"label": "Late"}]}
    return data


class SiteConfigTests(unittest.TestCase):
    def test_the_original_site_is_the_default_and_carries_its_layer_axis(self):
        self.assertEqual(site_config.SITE["slug"], "eval-gov-paper")
        self.assertEqual([value["label"] for value in site_config.AXIS["values"]], ["Spec", "Runtime", "Behavior", "Ecosystem"])
        self.assertEqual(site_config.resolve_root(""), ENGINE)

    def test_normalise_fills_colours_files_and_an_absent_axis(self):
        site = site_config.normalise(config())
        self.assertIsNone(site["axis"])
        self.assertEqual(site["files"]["dashboard"], "dashboard.html")
        self.assertEqual(len({topic["color"] for topic in site["topics"]}), 2)
        self.assertEqual(site["scout"]["min_relevance_hits"], 0)

    def test_validate_rejects_configs_the_engine_cannot_run(self):
        for change, message in (
            ({"slug": "Bad Slug"}, "slug"),
            ({"topics": config()["topics"][:1]}, "topics"),
            ({"scout": {"queries": []}}, "queries"),
            ({"topics": [{**config()["topics"][0], "id": "out_of_scope"}, config()["topics"][1]]}, "reserved"),
            ({"axis": {"name": "Stages", "values": [{"label": "Only one"}]}}, "axis"),
        ):
            with self.assertRaisesRegex(ValueError, message):
                site_config.validate({**config(), **change})


class LlmTests(unittest.TestCase):
    SCHEMA = {
        "type": "object", "additionalProperties": False, "required": ["ok", "items"],
        "properties": {"ok": {"type": "boolean"}, "items": {"type": "array", "items": {"type": "string", "enum": ["a", "b"]}}},
    }

    def test_schema_check_catches_missing_extra_and_wrong_values(self):
        llm.check_schema({"ok": True, "items": ["a"]}, self.SCHEMA)
        for bad in ({"ok": True}, {"ok": 1, "items": []}, {"ok": True, "items": ["c"]}, {"ok": True, "items": [], "more": 1}):
            with self.assertRaises(ValueError):
                llm.check_schema(bad, self.SCHEMA)

    def test_json_is_found_inside_prose_and_code_fences(self):
        self.assertEqual(llm.extract_json('Here you go:\n```json\n{"ok": true, "items": []}\n```'), {"ok": True, "items": []})
        with self.assertRaisesRegex(RuntimeError, "no JSON"):
            llm.extract_json("I cannot help with that.")

    def test_settings_prefer_the_environment_and_reject_unknown_providers(self):
        site = {"llm": {"provider": "codex-cli", "model": "m1"}}
        self.assertEqual(llm.settings(site)["provider"], "codex-cli")
        with patch.dict(os.environ, {"EVAPAPER_LLM_PROVIDER": "copilot-cli", "EVAPAPER_LLM_MODEL": "m2"}):
            self.assertEqual(llm.settings(site), {"provider": "copilot-cli", "model": "m2", "endpoint": ""})
        with patch.dict(os.environ, {"EVAPAPER_LLM_PROVIDER": "nonsense"}):
            with self.assertRaisesRegex(RuntimeError, "unknown LLM provider"):
                llm.settings(site)

    def test_cli_backends_build_the_documented_commands(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append((command, kwargs))
            if command[0] == "codex":
                Path(command[command.index("-o") + 1]).write_text('{"ok": true, "items": ["a"]}')

            class Done:
                returncode, stderr, stdout = 0, "", 'Sure.\n{"ok": true, "items": ["b"]}'
            return Done()

        with patch.object(llm.subprocess, "run", side_effect=fake_run):
            codex = llm.complete_json("prompt", self.SCHEMA, "system", chosen={"provider": "codex-cli", "model": "gpt-x", "endpoint": ""})
            copilot = llm.complete_json("prompt", self.SCHEMA, "system", chosen={"provider": "copilot-cli", "model": "", "endpoint": ""})
        self.assertEqual((codex["items"], copilot["items"]), (["a"], ["b"]))
        codex_command, codex_kwargs = calls[0]
        self.assertEqual(codex_command[:2], ["codex", "exec"])
        self.assertIn("--output-schema", codex_command)
        self.assertEqual(codex_kwargs["input"], "system\n\nprompt")
        self.assertEqual(calls[1][0][0], "copilot")
        self.assertIn("-p", calls[1][0])

    def test_a_reply_that_breaks_the_schema_is_rejected(self):
        class Done:
            returncode, stderr, stdout = 0, "", '{"ok": "yes", "items": []}'
        with patch.object(llm.subprocess, "run", return_value=Done()):
            with self.assertRaisesRegex(RuntimeError, "did not match"):
                llm.complete_json("p", self.SCHEMA, "s", chosen={"provider": "copilot-cli", "model": "", "endpoint": ""})

    def test_azure_addresses_are_reduced_to_the_v1_base(self):
        for given in (
            "https://res.openai.azure.com",
            "https://res.openai.azure.com/",
            "https://res.openai.azure.com/openai/v1/",
            "https://res.openai.azure.com/openai/deployments/gpt/chat/completions?api-version=2024-10-21",
        ):
            self.assertEqual(llm.azure_base_url(given), "https://res.openai.azure.com/openai/v1")
        self.assertEqual(
            llm.azure_base_url("https://res.services.ai.azure.com/api/projects/my-project"),
            "https://res.services.ai.azure.com/openai/v1",
        )

    def test_azure_sign_in_uses_an_az_token_and_tries_the_second_audience_on_401(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.path, self.headers.get("Authorization"), self.headers.get("api-key"), body["model"]))
                if self.headers.get("Authorization") == "Bearer token-for-https://ai.azure.com":
                    self.send_response(401)
                    self.end_headers()
                    self.wfile.write(b'{"error": "wrong audience"}')
                    return
                payload = json.dumps({"choices": [{"message": {"content": '{"ok": true, "items": ["a"]}'}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        commands = []

        def fake_az(command, **kwargs):
            commands.append(command)

            class Done:
                returncode, stderr = 0, ""
                stdout = "token-for-" + command[command.index("--resource") + 1] + "\n"
            return Done()

        chosen = {"provider": "azure-cli", "model": "my-deployment",
                  "endpoint": f"http://127.0.0.1:{server.server_address[1]}/api/projects/demo"}
        with patch.object(llm.subprocess, "run", side_effect=fake_az):
            output = llm.complete_json("prompt", self.SCHEMA, "system", chosen=chosen)
        self.assertEqual(output, {"ok": True, "items": ["a"]})
        self.assertEqual([command[:3] for command in commands], [["az", "account", "get-access-token"]] * 2)
        self.assertEqual(seen, [
            ("/openai/v1/chat/completions", "Bearer token-for-https://ai.azure.com", None, "my-deployment"),
            ("/openai/v1/chat/completions", "Bearer token-for-https://cognitiveservices.azure.com", None, "my-deployment"),
        ])

    def test_azure_sign_in_that_is_refused_everywhere_says_what_to_check(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(403)
                self.end_headers()
                self.wfile.write(b'{"error": "no role"}')

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        class Done:
            returncode, stderr, stdout = 0, "", "tok\n"

        chosen = {"provider": "azure-cli", "model": "d", "endpoint": f"http://127.0.0.1:{server.server_address[1]}"}
        with patch.object(llm.subprocess, "run", return_value=Done()):
            with self.assertRaisesRegex(RuntimeError, "Cognitive Services OpenAI User"):
                llm.complete_json("p", self.SCHEMA, "s", chosen=chosen)

        class Failed:
            returncode, stderr, stdout = 1, "Please run 'az login' to setup account.", ""

        with patch.object(llm.subprocess, "run", return_value=Failed()):
            with self.assertRaisesRegex(RuntimeError, "az login"):
                llm.complete_json("p", self.SCHEMA, "s", chosen=chosen)

    def test_openai_compatible_endpoint_gets_the_key_and_falls_back_to_json_mode(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.path, self.headers.get("Authorization"), body["response_format"]["type"], body["model"]))
                if body["response_format"]["type"] == "json_schema":
                    self.send_response(400)
                    self.end_headers()
                    self.wfile.write(b'{"error": "json_schema is not supported"}')
                    return
                payload = json.dumps({"choices": [{"message": {"content": '{"ok": true, "items": ["a", "b"]}'}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        chosen = {"provider": "openai-compatible", "model": "my-model", "endpoint": f"http://127.0.0.1:{server.server_address[1]}/v1"}
        with patch.dict(os.environ, {"EVAPAPER_LLM_API_KEY": "secret-key"}):
            output = llm.complete_json("prompt", self.SCHEMA, "system", chosen=chosen)
        self.assertEqual(output, {"ok": True, "items": ["a", "b"]})
        self.assertEqual(seen, [
            ("/v1/chat/completions", "Bearer secret-key", "json_schema", "my-model"),
            ("/v1/chat/completions", "Bearer secret-key", "json_object", "my-model"),
        ])


def turn(message="Next question?", complete=False, **fields):
    return {"message": message, "draft": {**interview.EMPTY_DRAFT, **fields}, "complete": complete}


FULL = dict(
    scope="fairness in recommender systems.", name="RecSys Fairness!", headline="", tagline="One line.",
    scope_in="In.", scope_out="Out.",
    topics=[
        {"id": "Fairness Metrics", "label": "Fairness metrics", "definition": "Measures.", "keywords": ["Metric "]},
        {"id": "", "label": "Fairness metrics", "definition": "Duplicate label.", "keywords": []},
        {"id": "9lives", "label": "Mitigation", "definition": "Fixes.", "keywords": []},
    ],
    queries=["fair recommendation", " "], relevance_terms=["Fair", "fair", "bias"],
    monthly_budget_usd=10, schedule="weekly",
)


class InterviewTests(unittest.TestCase):
    CHOSEN = {"provider": "claude-cli", "model": "claude-opus-5-5", "endpoint": ""}

    def test_the_interview_never_runs_past_the_step_limit(self):
        session = interview.new_session(self.CHOSEN)
        prompts = []

        def fake(prompt, chosen):
            prompts.append(prompt)
            return turn()

        with patch.object(interview, "ask_llm", side_effect=fake):
            for _ in range(interview.MAX_STEPS + 5):
                interview.answer(session, "I don't know")
        self.assertEqual(session["step"], interview.MAX_STEPS)
        self.assertEqual(len(prompts), interview.MAX_STEPS)
        self.assertTrue(session["complete"])
        self.assertNotIn("This is the last turn", prompts[-2])
        self.assertIn("This is the last turn", prompts[-1])
        self.assertIn("You have 0 of 30 answers left", prompts[-1])

    def test_finishing_early_forces_defaults_and_keeps_the_transcript(self):
        session = interview.new_session(self.CHOSEN)
        with patch.object(interview, "ask_llm", return_value=turn("Summary.", **FULL)) as ask:
            interview.answer(session, "Explain it", finish=True)
        self.assertIn("This is the last turn", ask.call_args[0][0])
        self.assertEqual([entry["role"] for entry in session["transcript"]], ["assistant", "person", "assistant"])
        self.assertTrue(session["complete"])

    def test_a_finished_draft_becomes_a_config_the_engine_accepts(self):
        site = interview.to_site_config({**interview.EMPTY_DRAFT, **FULL}, self.CHOSEN)
        self.assertEqual((site["slug"], site["scope"]), ("recsys-fairness", "fairness in recommender systems"))
        self.assertEqual([topic["id"] for topic in site["topics"]], ["fairness_metrics", "fairness_metrics_2", "topic_9lives"])
        self.assertEqual(site["topics"][0]["keywords"], ["metric"])
        self.assertEqual(site["scout"], {"queries": ["fair recommendation"], "relevance_terms": ["bias", "fair"]})
        self.assertIsNone(site["axis"])
        self.assertEqual(site["budget"], {"monthly_usd": 10, "schedule": "weekly"})
        self.assertEqual(site["headline"], "Fairness in recommender systems.")
        site_config.validate(site)

    def test_an_axis_is_kept_only_when_it_has_a_name_and_two_values(self):
        draft = {**interview.EMPTY_DRAFT, **FULL, "axis_name": "Pipeline stage", "axis_item": "stage",
                 "axis_values": [{"label": "Data", "definition": ""}, {"label": "Ranking", "definition": ""}, {"label": " ", "definition": ""}]}
        axis = interview.to_site_config(draft, self.CHOSEN)["axis"]
        self.assertEqual((axis["item"], [value["label"] for value in axis["values"]]), ("Stage", ["Data", "Ranking"]))
        self.assertIsNone(interview.to_site_config({**draft, "axis_name": ""}, self.CHOSEN)["axis"])

    def test_an_unfinished_draft_is_reported_not_created(self):
        with self.assertRaisesRegex(ValueError, "topics"):
            interview.to_site_config({**interview.EMPTY_DRAFT, "scope": "something", "name": "x"}, self.CHOSEN)


class NewSiteTests(unittest.TestCase):
    def test_a_site_needs_consent_and_gets_its_files(self):
        with tempfile.TemporaryDirectory() as temp:
            sites = Path(temp)
            with self.assertRaisesRegex(ValueError, "terms"):
                new_site.create_site(config(), sites)
            root = new_site.create_site(config(), sites, consent=True)
            saved = json.loads((root / "site.json").read_text(encoding="utf-8"))
            self.assertTrue(saved["consent"]["accepted"])
            self.assertEqual(saved["publish"]["hub_url"], new_site.LOCAL_HUB)
            for name in ("report.md", "memory/scout_log.md", "data/daily_scouts"):
                self.assertTrue((root / name).exists(), name)
            with self.assertRaises(FileExistsError):
                new_site.create_site(config(), sites, consent=True)

    def test_the_engine_builds_a_dashboard_for_a_site_without_an_axis(self):
        with tempfile.TemporaryDirectory() as temp:
            root = new_site.create_site(config(), Path(temp), consent=True)
            log = root / "memory" / "scout_log.md"
            log.write_text(
                log.read_text(encoding="utf-8")
                + "## Run\n\n### New Papers (Found: 20270105)\n"
                "1. **An alpha study** (arXiv:2701.00001) — 2027. Score=5.00, Citations=1. "
                "URL: https://arxiv.org/abs/2701.00001 — **Level unassigned**\n"
                "2. **Something else entirely** — 2027. Score=4.00, Citations=0. "
                "URL: https://doi.org/10.1000/xyz — **Level unassigned**\n",
                encoding="utf-8",
            )
            done = subprocess.run(
                [sys.executable, str(ENGINE / "scripts" / "governance_dashboard.py")],
                env={**os.environ, "EVAPAPER_SITE": str(root)}, capture_output=True, text=True,
            )
            self.assertEqual(done.returncode, 0, done.stderr)
            data = json.loads((root / "data" / "dashboard.json").read_text(encoding="utf-8"))
            self.assertIsNone(data["axis"])
            self.assertEqual((data["site"]["slug"], data["paper_count"], data["layer_mix"]), ("demo-topic", 2, []))
            self.assertEqual({paper["topic"] for paper in data["papers"]}, {"alpha", "unclassified"})
            self.assertEqual(data["papers"][0]["discovered"], "2027-01-05")
            html = (root / "dashboard.html").read_text(encoding="utf-8")
            self.assertIn("<h1>Demo topic.</h1>", html)
            self.assertIn("Knowledge net", html)
            index = json.loads((root / "data" / "site_index.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(paper["key"] for paper in index["papers"]), ["arxiv:2701.00001", "doi:10.1000/xyz"])
            # The original site is untouched by a run for another site.
            self.assertEqual(site_config.SITE["slug"], "eval-gov-paper")


class BriefTests(unittest.TestCase):
    """A site made online from a written brief, with the LLM reply stubbed."""

    BRIEF = (
        "I follow alpha and beta work.\n"
        "Known papers: [Alpha one](https://arxiv.org/pdf/2401.00001v2) and "
        "https://dl.acm.org/doi/10.1145/1234567.7654321 on beta.\n"
    )

    def reply(self, *_args):
        draft = {
            **interview.EMPTY_DRAFT, "scope": "alpha and beta work", "name": "alpha-beta",
            "headline": "Alpha and beta.", "queries": ["alpha beta"], "schedule": "weekly",
            "topics": [
                {"id": "alpha", "label": "Alpha work", "definition": "Papers about alpha.", "keywords": ["alpha"]},
                {"id": "beta", "label": "Beta work", "definition": "Papers about beta.", "keywords": ["beta"]},
            ],
        }
        seeds = [
            {"title": "Alpha **one**", "url": "https://arxiv.org/pdf/2401.00001v2", "note": "Shows alpha.\nURL: x", "topic": "alpha"},
            {"title": "Beta two", "url": "https://dl.acm.org/doi/10.1145/1234567.7654321", "note": "", "topic": "nowhere"},
            {"title": "Invented", "url": "https://arxiv.org/abs/2499.99999", "note": "Not in the brief.", "topic": "beta"},
        ]
        return {"draft": draft, "seeds": seeds, "summary": "Made a site."}

    def create(self, text, folder, **options):
        with patch.object(site_from_brief, "ask_llm", self.reply):
            return site_from_brief.create_from_brief(
                text, sites_dir=Path(folder) / "sites", registry=Path(folder) / "registry" / "sites.json",
                chosen={"provider": "claude-cli", "model": "", "endpoint": ""}, today="2026-12-01", **options,
            )

    def test_a_request_header_is_split_from_the_brief(self):
        header, brief = site_from_brief.parse_request("name: my-site\naccept-public-terms: yes\n---\nThe brief.\n")
        self.assertEqual(header, {"name": "my-site", "accept-public-terms": "yes"})
        self.assertEqual(brief, "The brief.")
        self.assertEqual(site_from_brief.parse_request("Topic: a list\nof things\n"), ({}, "Topic: a list\nof things"))

    def test_a_brief_without_consent_creates_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "public-site terms"):
                self.create(self.BRIEF, folder)
            self.assertFalse((Path(folder) / "sites").exists())

    def test_a_brief_becomes_a_registered_site_with_only_the_papers_it_cites(self):
        with tempfile.TemporaryDirectory() as folder:
            made = self.create("name: My Topic\naccept-public-terms: yes\n---\n" + self.BRIEF, folder)
            self.assertEqual((made["slug"], made["seeds"]), ("my-topic", 2))
            root = Path(folder) / "sites" / "my-topic"
            log = (root / "memory" / "scout_log.md").read_text(encoding="utf-8")
            self.assertIn("### New Papers (Found: 20261201)", log)
            self.assertIn(
                "1. **Alpha one** (arXiv:2401.00001) — Shows alpha. URL x. Curator's topic: Alpha work. "
                "URL: https://arxiv.org/abs/2401.00001", log,
            )
            self.assertIn("2. **Beta two** — Named in the site brief. URL: https://dl.acm.org/doi/10.1145/1234567.7654321", log)
            self.assertNotIn("Invented", log)
            self.assertEqual((root / "brief.md").read_text(encoding="utf-8"), self.BRIEF)
            registry = json.loads((Path(folder) / "registry" / "sites.json").read_text(encoding="utf-8"))
            self.assertEqual(registry[0]["url"], "../sites/my-topic/")
            second = self.create(self.BRIEF, folder, name="my-topic", consent=True)
            self.assertEqual(second["slug"], "my-topic-2")


class PublishSitesTests(unittest.TestCase):
    def site(self, folder, schedule, slug="demo-topic"):
        root = Path(folder) / slug
        root.mkdir(parents=True)
        (root / "site.json").write_text(json.dumps({**config(slug), "budget": {"schedule": schedule}}), encoding="utf-8")
        return publish_sites.list_sites(Path(folder))[-1]

    def test_each_mode_decides_whether_to_scout_and_to_use_the_llm(self):
        from datetime import datetime, timezone
        monday = datetime(2026, 11, 30, tzinfo=timezone.utc)
        tuesday = datetime(2026, 12, 1, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as folder:
            weekly = self.site(folder, "weekly")
            self.assertEqual(publish_sites.plan(weekly, "rebuild", monday), (False, False))
            self.assertEqual(publish_sites.plan(weekly, "analyse", monday), (False, True))
            self.assertEqual(publish_sites.plan(weekly, "full", tuesday), (True, True))
            self.assertEqual(publish_sites.plan(weekly, "scheduled", monday), (True, True))
            self.assertEqual(publish_sites.plan(weekly, "scheduled", tuesday), (False, False))
            self.assertEqual(publish_sites.plan(weekly, "scheduled", tuesday, every_day=True), (True, True))
            self.assertEqual(publish_sites.plan(weekly, "new", tuesday), (True, True))
            scouts = weekly["root"] / "data" / "daily_scouts"
            scouts.mkdir(parents=True)
            (scouts / "scout_2026-11-30.json").write_text("{}", encoding="utf-8")
            self.assertEqual(publish_sites.plan(weekly, "scheduled", monday), (False, False))
            (weekly["root"] / "dashboard.html").write_text("built", encoding="utf-8")
            self.assertEqual(publish_sites.plan(weekly, "new", tuesday), (False, False))
        with tempfile.TemporaryDirectory() as folder:
            manual = self.site(folder, "manual")
            self.assertEqual(publish_sites.plan(manual, "scheduled", monday), (False, False))
            self.assertEqual(publish_sites.plan(manual, "scheduled", monday, every_day=True), (True, True))
            self.assertEqual(publish_sites.plan(self.site(folder, "daily", "other-topic"), "scheduled", tuesday), (True, True))

    def test_folders_without_a_usable_site_file_are_left_out(self):
        with tempfile.TemporaryDirectory() as folder:
            self.site(folder, "daily")
            (Path(folder) / "renamed").mkdir()
            (Path(folder) / "renamed" / "site.json").write_text(json.dumps(config("other-name")), encoding="utf-8")
            (Path(folder) / "broken").mkdir()
            (Path(folder) / "broken" / "site.json").write_text("{}", encoding="utf-8")
            (Path(folder) / "notes").mkdir()
            with patch("sys.stderr"):
                found = publish_sites.list_sites(Path(folder))
            self.assertEqual([site["slug"] for site in found], ["demo-topic"])

    def test_a_site_is_staged_in_its_own_folder_without_hosting_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            sites, output = Path(folder) / "sites", Path(folder) / "out"
            site = self.site(sites, "manual")
            new_site.ensure_files(site["root"], site["config"])
            results = publish_sites.publish(sites, output, "rebuild", log=lambda *_: None)
            self.assertEqual(results, {"demo-topic": "rebuilt"})
            self.assertTrue((output / "demo-topic" / "index.html").is_file())
            self.assertTrue((output / "demo-topic" / "site-index.json").is_file())
            self.assertFalse((output / "demo-topic" / "staticwebapp.config.json").exists())


class BuilderPageTests(unittest.TestCase):
    def test_the_page_carries_the_interview_and_knows_where_it_runs(self):
        import build_app_page
        hosted = build_app_page.render_page("hosted", "../hub/")
        local = build_app_page.render_page("local", "https://example.org/hub/")
        for page in (hosted, local):
            for marker in ("__SPEC__", "__MODE__", "__HOME__"):
                self.assertNotIn(marker, page)
            self.assertIn(json.dumps(interview.OPENING)[1:-1][:60], page)
        self.assertIn('const MODE="hosted";', hosted)
        self.assertIn('const MODE="local";', local)
        self.assertIn('href="../hub/"', hosted)
        with self.assertRaises(ValueError):
            build_app_page.render_page("cloud", "")

    def test_the_spec_matches_what_the_python_interview_uses(self):
        spec = interview.spec()
        self.assertEqual((spec["max_steps"], spec["turn_schema"]), (interview.MAX_STEPS, interview.TURN_SCHEMA))
        prompt = interview.build_prompt(interview.new_session({}), "hello", True)
        self.assertTrue(prompt.endswith(
            spec["instructions"].format(steps_left=30, max_steps=30, force=spec["force_text"])
        ))

    def test_a_site_that_starts_as_site_json_alone_gets_its_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "demo-topic"
            root.mkdir()
            site = site_config.normalise(config())
            (root / "site.json").write_text(json.dumps(site), encoding="utf-8")
            self.assertEqual(new_site.ensure_files(root, site), ["report.md", "memory/scout_log.md"])
            self.assertEqual(new_site.ensure_files(root, site), [])
            self.assertTrue((root / "data" / "daily_scouts").is_dir())


class HubTests(unittest.TestCase):
    def index(self, slug, keys, topics):
        return {"slug": slug, "name": slug, "headline": f"{slug}.", "scope": "", "updated": "2027-01-05",
                "paper_count": len(keys), "topics": [{"id": t, "label": t, "count": 1} for t in topics],
                "papers": [{"key": key, "title": f"Paper {key}", "url": f"https://example.org/{key}", "topic": "x"} for key in keys]}

    def test_sites_are_linked_by_shared_papers_and_missing_indexes_are_tolerated(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            (base / "registry").mkdir()
            for slug, keys, topics in (
                ("one", ["arxiv:1", "arxiv:2", "doi:a"], ["Agent safety"]),
                ("two", ["arxiv:2", "doi:a", "doi:b"], ["Robot planning"]),
                ("three", ["doi:z"], ["Protein folding"]),
            ):
                (base / f"{slug}.json").write_text(json.dumps(self.index(slug, keys, topics)), encoding="utf-8")
            registry = [{"slug": slug, "index": f"{slug}.json", "url": f"https://{slug}.example/"} for slug in ("one", "two", "three")]
            registry.append({"slug": "gone", "name": "Gone", "index": "missing.json"})
            (base / "registry" / "sites.json").write_text(json.dumps(registry), encoding="utf-8")
            net = build_hub.build(base / "registry" / "sites.json", base / "hub")
            self.assertEqual([(link["source"], link["target"], link["shared_papers"]) for link in net["links"]], [("one", "two", 2)])
            self.assertEqual(net["paper_count"], 5)
            self.assertEqual([site["available"] for site in net["sites"]], [True, True, True, False])
            page = (base / "hub" / "index.html").read_text(encoding="utf-8")
            self.assertIn("2 shared papers", page)
            self.assertIn('href="https://one.example/"', page)
            self.assertIn("could not be read", page)

    def test_related_topics_link_sites_only_with_enough_shared_vocabulary(self):
        left = {"slug": "a", "index": "a.json"}
        right = {"slug": "b", "index": "b.json"}
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            (base / "a.json").write_text(json.dumps(self.index("a", ["k1"], ["Agent safety benchmarks", "Runtime guardrails"])), encoding="utf-8")
            (base / "b.json").write_text(json.dumps(self.index("b", ["k2"], ["Safety benchmarks", "Guardrails audit", "Agent tools"])), encoding="utf-8")
            net = build_hub.build_net([left, right], base)
            self.assertEqual(net["links"][0]["shared_papers"], 0)
            self.assertEqual(net["links"][0]["shared_terms"], ["agent", "benchmarks", "guardrails", "safety"])
            (base / "b.json").write_text(json.dumps(self.index("b", ["k2"], ["Safety culture"])), encoding="utf-8")
            self.assertEqual(build_hub.build_net([left, right], base)["links"], [])


class AppServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        sites = Path(self.temp.name) / "sites"
        sites.mkdir()
        import app
        self.app = app
        for target, name, value in (
            (site_config, "SITES_DIR", sites),
            (app, "REGISTRY", Path(self.temp.name) / "registry" / "sites.json"),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        app.STATE.update(session=None, runs={})
        self.server = app.serve(0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def call(self, path, body=None, host=None):
        request = Request(self.base + path, data=json.dumps(body).encode() if body is not None else None,
                          headers={"Content-Type": "application/json", **({"Host": host} if host else {})})
        try:
            with urlopen(request) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def test_the_whole_flow_from_consent_to_a_created_site(self):
        self.assertEqual(self.call("/api/state", host="evil.example")[0], 403)
        state = self.call("/api/state")[1]
        self.assertEqual((state["max_steps"], state["sites"]), (30, []))
        self.assertEqual(self.call("/api/answer", {"text": "hi"})[0], 400)
        status, body = self.call("/api/start", {"provider": "openai-compatible", "endpoint": "http://x/v1", "model": "m", "api_key": "k"})
        self.assertEqual((status, "terms" in body["error"]), (400, True))
        with patch.dict(os.environ, {}, clear=False):
            status, session = self.call("/api/start", {"provider": "openai-compatible", "endpoint": "http://x/v1", "model": "m", "api_key": "k", "consent": True})
            self.assertEqual((status, session["step"], session["transcript"][0]["text"]), (200, 0, interview.OPENING))
            with patch.object(interview, "ask_llm", return_value=turn("What next?", scope="fairness")):
                status, session = self.call("/api/answer", {"text": "fairness"})
            self.assertEqual((session["step"], session["complete"], session["draft"]["scope"]), (1, False, "fairness"))
            with patch.object(interview, "ask_llm", return_value=turn("Done.", complete=True, **FULL)):
                status, session = self.call("/api/answer", {"text": "use defaults", "finish": True})
            self.assertEqual((session["complete"], session["config"]["slug"]), (True, "recsys-fairness"))
            self.assertEqual(session["config"]["llm"], {"provider": "openai-compatible", "model": "m", "endpoint": "http://x/v1"})
            status, made = self.call("/api/create", {"config": session["config"]})
            self.assertEqual((status, made["slug"]), (200, "recsys-fairness"))
        saved = (site_config.SITES_DIR / "recsys-fairness" / "site.json").read_text(encoding="utf-8")
        self.assertNotIn('"k"', saved)
        self.assertNotIn("api_key", saved)
        registry = json.loads(self.app.REGISTRY.read_text(encoding="utf-8"))
        self.assertEqual(registry[0]["index"], "sites/recsys-fairness/data/site_index.json")
        self.assertEqual(self.call("/api/create", {"config": session["config"]})[0], 400)
        self.assertEqual(self.call("/api/run", {"slug": "../etc"})[0], 400)
        self.assertEqual([site["slug"] for site in self.call("/api/state")[1]["sites"]], ["recsys-fairness"])


if __name__ == "__main__":
    unittest.main()
