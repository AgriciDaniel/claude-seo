"""Helpers for tests of approval: the state folder is the temporary one from conftest.py."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import approval_gate

ROOT = Path(__file__).resolve().parents[1]


def load(rel: str, name: str | None = None):
    """Load a script as a fresh module, so its settings are read again."""
    path = ROOT / rel
    spec = importlib.util.spec_from_file_location(name or f"gated_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def costs_module(config_dir: Path):
    old = os.environ.get("CLAUDE_SEO_CONFIG_DIR")
    os.environ["CLAUDE_SEO_CONFIG_DIR"] = str(config_dir)
    try:
        return load("scripts/dataforseo_costs.py")
    finally:
        if old is None:
            del os.environ["CLAUDE_SEO_CONFIG_DIR"]
        else:
            os.environ["CLAUDE_SEO_CONFIG_DIR"] = old


def approve_budget(config_dir: Path, **values) -> None:
    """Save a budget the way `config` does after a person approved it."""
    costs = costs_module(config_dir)
    cfg = {**costs.DEFAULT_CONFIG, **values}
    cfg["approval"] = {"day": "2026-12-22", "seal": costs._budget_seal(cfg, "2026-12-22")}
    costs._save_config(cfg)


def ticket(plan_id: str) -> str:
    return approval_gate._issue(plan_id)


def run_main(module, monkeypatch, capsys, argv: list[str], *, approved: str | None = None) -> tuple[int, str, str]:
    """Run a script's main() in this process. Returns (exit code, stdout, stderr)."""
    monkeypatch.setattr(sys, "argv", argv)
    if approved is None:
        monkeypatch.delenv(approval_gate.TICKET_ENV, raising=False)
    else:
        monkeypatch.setenv(approval_gate.TICKET_ENV, approved)
    capsys.readouterr()
    try:
        code = module.main()
    except SystemExit as exc:
        code = exc.code
    out = capsys.readouterr()
    return (0 if code is None else code), out.out, out.err


def plan_of(stdout: str) -> dict:
    """The refusal JSON that a script printed instead of acting."""
    body = json.loads(stdout[stdout.index("{"):])
    assert body["status"] == "approval_required", body
    assert body["done"] is False
    return body
