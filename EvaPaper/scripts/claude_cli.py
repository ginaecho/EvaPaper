#!/usr/bin/env python3
"""Run one headless Claude Code request and return its schema-checked output.

The Claude Code CLI authenticates with a Claude subscription through the
``CLAUDE_CODE_OAUTH_TOKEN`` environment variable, so no API key is needed.
"""

from __future__ import annotations

import json
import subprocess

MODEL = "claude-opus-5-5"
TIMEOUT_SECONDS = 1800


def run_claude(
    prompt: str,
    schema: dict,
    system_prompt: str,
    model: str = MODEL,
    label: str = "claude",
    timeout: int = TIMEOUT_SECONDS,
) -> dict:
    """Send ``prompt`` on stdin and return the structured output as a dict."""
    command = [
        "claude", "-p",
        "--model", model,
        "--output-format", "json",
        "--json-schema", json.dumps(schema),
        "--system-prompt", system_prompt,
        "--tools", "",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--permission-prompts", "none",
    ]
    try:
        completed = subprocess.run(command, input=prompt, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:
        raise RuntimeError("the `claude` CLI is not installed or not on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"claude did not finish within {timeout} seconds") from exc
    try:
        envelope = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        detail = (completed.stderr or completed.stdout).strip()[-600:]
        raise RuntimeError(f"claude exited {completed.returncode} without a JSON result: {detail}") from exc
    if envelope.get("is_error") or completed.returncode != 0:
        raise RuntimeError(f"claude reported a failure: {str(envelope.get('result'))[:600]}")
    output = envelope.get("structured_output")
    if not isinstance(output, dict):
        raise RuntimeError(f"claude returned no structured output: {str(envelope.get('result'))[:600]}")
    served = sorted(envelope.get("modelUsage") or {})
    if served:
        print(f"[{label}] models used: {', '.join(served)}; cost reported: ${envelope.get('total_cost_usd')}")
    return output
