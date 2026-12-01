#!/usr/bin/env python3
"""One way to ask an LLM for schema-checked JSON, over four interchangeable backends.

Backends:
    claude-cli         Claude Code CLI on a Claude subscription (``claude -p``)
    codex-cli          Codex CLI on a ChatGPT subscription or key (``codex exec``)
    copilot-cli        GitHub Copilot CLI on a Copilot subscription (``copilot -p``)
    azure-cli          Azure OpenAI / Foundry signed in with ``az login``, no API key
    openai-compatible  Any chat-completions endpoint, with your own key

The backend and model come from the site's ``site.json`` (``llm.provider``,
``llm.model``, ``llm.endpoint``) and can be overridden with the environment
variables ``EVAPAPER_LLM_PROVIDER``, ``EVAPAPER_LLM_MODEL`` and
``EVAPAPER_LLM_ENDPOINT``. An API key is read only from ``EVAPAPER_LLM_API_KEY``
and is never written to disk.

Whatever the backend returns is checked against the JSON schema here, so a
backend without native schema support cannot pass malformed output along.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from claude_cli import run_claude

PROVIDERS = ("claude-cli", "codex-cli", "copilot-cli", "azure-cli", "openai-compatible")
CLI_BINARIES = {"claude-cli": "claude", "codex-cli": "codex", "copilot-cli": "copilot", "azure-cli": "az"}
# Token audiences Azure accepts for its OpenAI-compatible endpoint, tried in order.
AZURE_RESOURCES = ("https://ai.azure.com", "https://cognitiveservices.azure.com")
DEFAULT_MODELS = {"claude-cli": "claude-opus-5-5"}
TIMEOUT_SECONDS = 1800


def settings(site: dict | None = None) -> dict:
    """Resolve provider, model and endpoint from the environment, then the site."""
    if site is None:
        from site_config import SITE as site
    configured = site.get("llm", {})
    provider = os.environ.get("EVAPAPER_LLM_PROVIDER") or configured.get("provider") or "claude-cli"
    if provider not in PROVIDERS:
        raise RuntimeError(f"unknown LLM provider {provider!r}; choose one of {', '.join(PROVIDERS)}")
    model = os.environ.get("EVAPAPER_LLM_MODEL") or configured.get("model") or DEFAULT_MODELS.get(provider, "")
    endpoint = os.environ.get("EVAPAPER_LLM_ENDPOINT") or configured.get("endpoint") or ""
    return {"provider": provider, "model": model, "endpoint": endpoint}


def model_label(site: dict | None = None) -> str:
    """How an analysis names the model that produced it."""
    chosen = settings(site)
    return f"{chosen['model'] or 'default model'} via {chosen['provider']}"


def available_providers() -> dict[str, bool]:
    """Which backends can run on this machine right now."""
    found = {provider: shutil.which(binary) is not None for provider, binary in CLI_BINARIES.items()}
    found["openai-compatible"] = True
    return found


# --------------------------------------------------------------------------
# Schema checking
# --------------------------------------------------------------------------

_TYPES = {
    "object": dict, "array": list, "string": str, "boolean": bool,
    "integer": int, "number": (int, float),
}


def check_schema(value, schema: dict, path: str = "$") -> None:
    """Raise ValueError when ``value`` does not match the JSON-schema subset used here."""
    expected = schema.get("type")
    if expected:
        python_type = _TYPES[expected]
        wrong_bool = isinstance(value, bool) and expected in ("integer", "number")
        if not isinstance(value, python_type) or wrong_bool:
            raise ValueError(f"{path}: expected {expected}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{path}: {value!r} is not one of the allowed values")
    if expected == "object":
        for key in schema.get("required", []):
            if key not in value:
                raise ValueError(f"{path}: missing {key!r}")
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            extra = sorted(set(value) - set(properties))
            if extra:
                raise ValueError(f"{path}: unexpected {extra[0]!r}")
        for key, child in properties.items():
            if key in value:
                check_schema(value[key], child, f"{path}.{key}")
    if expected == "array" and "items" in schema:
        for index, item in enumerate(value):
            check_schema(item, schema["items"], f"{path}[{index}]")


def extract_json(text: str) -> dict:
    """Pull the JSON object out of a reply that may wrap it in prose or a code fence."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise RuntimeError(f"the model returned no JSON object: {text.strip()[:300]}")
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"the model returned malformed JSON: {exc}") from exc


def _json_instructions(schema: dict) -> str:
    return (
        "Reply with a single JSON object and nothing else: no prose and no code fence. "
        "The object must match this JSON Schema:\n" + json.dumps(schema)
    )


# --------------------------------------------------------------------------
# Backends
# --------------------------------------------------------------------------

def _run(command: list[str], prompt: str | None, binary: str, cwd: str | None = None) -> str:
    try:
        completed = subprocess.run(
            command, input=prompt, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, cwd=cwd,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"the `{binary}` CLI is not installed or not on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{binary} did not finish within {TIMEOUT_SECONDS} seconds") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()[-600:]
        raise RuntimeError(f"{binary} exited {completed.returncode}: {detail}")
    return completed.stdout


def _codex(prompt: str, schema: dict, system_prompt: str, model: str) -> dict:
    with tempfile.TemporaryDirectory() as temp:
        schema_path, output_path = Path(temp) / "schema.json", Path(temp) / "reply.json"
        schema_path.write_text(json.dumps(schema), encoding="utf-8")
        command = [
            "codex", "exec", "--skip-git-repo-check", "--sandbox", "read-only",
            "--output-schema", str(schema_path), "-o", str(output_path),
        ]
        if model:
            command += ["--model", model]
        command.append("-")  # read the prompt from stdin
        stdout = _run(command, f"{system_prompt}\n\n{prompt}", "codex", cwd=temp)
        reply = output_path.read_text(encoding="utf-8") if output_path.exists() else stdout
    return extract_json(reply)


def _copilot(prompt: str, schema: dict, system_prompt: str, model: str) -> dict:
    # A long prompt does not fit on a command line, so Copilot reads it from a file.
    with tempfile.TemporaryDirectory() as temp:
        (Path(temp) / "task.md").write_text(
            f"{system_prompt}\n\n{prompt}\n\n{_json_instructions(schema)}\n", encoding="utf-8",
        )
        command = [
            "copilot", "-s", "--allow-all-tools",
            "-p", "Read the file task.md in the current directory and do exactly what it asks. "
                  "Print only the JSON object it asks for.",
        ]
        if model:
            command += ["--model", model]
        return extract_json(_run(command, None, "copilot", cwd=temp))


def azure_base_url(endpoint: str) -> str:
    """Turn any Azure OpenAI or Foundry address into its ``/openai/v1`` base.

    Accepts a resource endpoint (``https://name.openai.azure.com``), a Foundry
    endpoint (``https://name.services.ai.azure.com``), or a Foundry project
    endpoint (``.../api/projects/<project>``), with or without the v1 path.
    """
    url = endpoint.strip().rstrip("/")
    for marker in ("/api/projects/", "/openai/"):
        if marker in url:
            url = url.split(marker)[0]
    if url.endswith("/openai"):
        url = url[: -len("/openai")]
    return f"{url}/openai/v1"


def _azure_token(resource: str) -> str:
    token = _run(
        ["az", "account", "get-access-token", "--resource", resource, "--query", "accessToken", "--output", "tsv"],
        None, "az",
    ).strip()
    if not token:
        raise RuntimeError("az returned no access token; run `az login` first")
    return token


def _azure(prompt: str, schema: dict, system_prompt: str, model: str, endpoint: str) -> dict:
    if not endpoint:
        raise RuntimeError("no Azure endpoint set: put llm.endpoint in site.json or set EVAPAPER_LLM_ENDPOINT")
    if not model:
        raise RuntimeError("no deployment name set: put llm.model in site.json or set EVAPAPER_LLM_MODEL")
    base = azure_base_url(endpoint)
    last_error: RuntimeError | None = None
    for resource in AZURE_RESOURCES:
        try:
            return _chat_completions(prompt, schema, system_prompt, model, base, _azure_token(resource), azure=True)
        except _Unauthorized as exc:
            last_error = exc  # the token audience did not fit this resource; try the other one
    raise RuntimeError(
        f"Azure rejected the sign-in ({last_error}). Check that `az login` used the right account "
        "and that it has the 'Cognitive Services OpenAI User' role on the resource."
    )


class _Unauthorized(RuntimeError):
    pass


def _openai_compatible(prompt: str, schema: dict, system_prompt: str, model: str, endpoint: str) -> dict:
    key = os.environ.get("EVAPAPER_LLM_API_KEY", "")
    return _chat_completions(prompt, schema, system_prompt, model, endpoint, key)


def _chat_completions(
    prompt: str, schema: dict, system_prompt: str, model: str, endpoint: str, key: str, azure: bool = False,
) -> dict:
    if not endpoint:
        raise RuntimeError("no endpoint set: put llm.endpoint in site.json or set EVAPAPER_LLM_ENDPOINT")
    if not model:
        raise RuntimeError("no model set: put llm.model in site.json or set EVAPAPER_LLM_MODEL")
    url = endpoint.rstrip("/")
    if not url.endswith("/chat/completions"):
        url += "/chat/completions"
    messages = [
        {"role": "system", "content": f"{system_prompt}\n\n{_json_instructions(schema)}"},
        {"role": "user", "content": prompt},
    ]
    formats = (
        {"type": "json_schema", "json_schema": {"name": "result", "schema": schema, "strict": True}},
        {"type": "json_object"},
    )
    last_error = ""
    for response_format in formats:
        body = json.dumps({"model": model, "messages": messages, "response_format": response_format}).encode()
        request = urllib.request.Request(url, data=body, headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {key}"} if key else {}),
            # Azure API keys travel in their own header; a sign-in token must not be sent there.
            **({"api-key": key} if key and not azure else {}),
        })
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:400]}"
            if exc.code == 400:
                continue  # the endpoint may not support strict schemas; try plain JSON mode
            if exc.code in (401, 403) and azure:
                raise _Unauthorized(last_error) from exc
            raise RuntimeError(f"the LLM endpoint refused the request ({last_error})") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"could not reach the LLM endpoint: {exc.reason}") from exc
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"unexpected reply from the LLM endpoint: {str(payload)[:300]}") from exc
        return extract_json(content or "")
    raise RuntimeError(f"the LLM endpoint refused the request ({last_error})")


def complete_json(
    prompt: str,
    schema: dict,
    system_prompt: str,
    label: str = "llm",
    site: dict | None = None,
    chosen: dict | None = None,
) -> dict:
    """Ask the configured backend and return output that matches ``schema``."""
    chosen = chosen or settings(site)
    provider, model = chosen["provider"], chosen["model"]
    if provider == "claude-cli":
        output = run_claude(prompt, schema, system_prompt, model=model, label=label)
    elif provider == "codex-cli":
        output = _codex(prompt, schema, system_prompt, model)
    elif provider == "copilot-cli":
        output = _copilot(prompt, schema, system_prompt, model)
    elif provider == "azure-cli":
        output = _azure(prompt, schema, system_prompt, model, chosen["endpoint"])
    else:
        output = _openai_compatible(prompt, schema, system_prompt, model, chosen["endpoint"])
    try:
        check_schema(output, schema)
    except ValueError as exc:
        raise RuntimeError(f"the model's reply did not match the expected format ({exc})") from exc
    return output
