"""Command-line interface for agentlint."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .analyzer import analyze_repo
from .fixer import fix_repo
from .formatters import (
    format_fix_summary,
    format_json,
    format_markdown,
    format_sarif,
    format_terminal,
)
from .rules import RULE_REGISTRY

_STARTER_AGENTS_MD = """# AGENTS.md

## Stack & Layout
- Keep startup instructions concise and link to deeper docs only when needed.

## Verification
- Run tests before finishing any code change: `pytest`

## Boundaries
- Never commit secrets, credentials, or personal machine paths.
- Do not modify unrelated files outside the requested task scope.
"""


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agentlint",
        description="Static analyzer, token-budget profiler, and auto-fixer for AGENTS.md, CLAUDE.md, .cursorrules, and SKILL.md.",
    )
    parser.add_argument("--version", action="version", version=f"agentlint {__version__}")
    sub = parser.add_subparsers(dest="command")

    p_check = sub.add_parser("check", help="Audit agent instruction files in a repository (default).")
    p_check.add_argument("path", nargs="?", default=".", help="Repository path to scan (default: .)")
    p_check.add_argument("--format", choices=["text", "json", "sarif", "markdown"], default="text")
    p_check.add_argument("--file-budget", type=int, default=1500, help="Per-file token budget (default: 1500)")
    p_check.add_argument("--total-budget", type=int, default=3500, help="Total startup context token budget (default: 3500)")
    p_check.add_argument("--ignore", default="", help="Comma-separated rule codes to ignore (e.g. AL008,AL009)")
    p_check.add_argument("--fail-on", choices=["none", "error", "warning"], default="error", help="Exit non-zero threshold (default: error)")
    p_check.add_argument("--min-score", type=int, default=None, help="Fail if health score is below this threshold")
    p_check.add_argument("--no-color", action="store_true", help="Disable ANSI color output")

    p_fix = sub.add_parser("fix", help="Preview or apply safe auto-fixes (deduplicate rules, strip filler).")
    p_fix.add_argument("path", nargs="?", default=".", help="Repository path to fix (default: .)")
    p_fix.add_argument("--apply", action="store_true", help="Write changes to disk (default is dry-run diff)")
    p_fix.add_argument("--no-diff", action="store_true", help="Hide unified diff output")

    sub.add_parser("rules", help="List all built-in lint rules (AL001-AL012).")

    p_init = sub.add_parser("init", help="Create a lean starter AGENTS.md in the target directory.")
    p_init.add_argument("path", nargs="?", default=".", help="Target directory (default: .)")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing AGENTS.md")

    return parser


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if not raw_args or (raw_args[0] not in {"check", "fix", "rules", "init", "-h", "--help", "--version"}):
        raw_args = ["check"] + raw_args

    parser = _build_parser()
    args = parser.parse_args(raw_args)

    if args.command == "rules":
        print(f"{'CODE':<7} {'SEV':<9} {'CATEGORY':<11} {'FIX':<5} SUMMARY")
        print("─" * 78)
        for meta in RULE_REGISTRY.values():
            fix_lbl = "yes" if meta.fixable else "no"
            print(f"{meta.code:<7} {meta.default_severity.value:<9} {meta.category:<11} {fix_lbl:<5} {meta.summary}")
        return 0

    if args.command == "init":
        target = Path(args.path).resolve() / "AGENTS.md"
        if target.exists() and not args.force:
            print(f"AGENTS.md already exists at {target}. Pass --force to overwrite.", file=sys.stderr)
            return 1
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_STARTER_AGENTS_MD, encoding="utf-8")
        print(f"Created lean AGENTS.md at {target}")
        return 0

    if args.command == "fix":
        summary = fix_repo(args.path, apply=args.apply)
        print(format_fix_summary(summary, show_diff=not args.no_diff))
        return 0

    ignore_set = {code.strip().upper() for code in args.ignore.split(",") if code.strip()}
    report = analyze_repo(
        args.path,
        file_budget=args.file_budget,
        total_budget=args.total_budget,
        ignore_rules=ignore_set,
    )

    if args.format == "json":
        print(format_json(report))
    elif args.format == "sarif":
        print(format_sarif(report))
    elif args.format == "markdown":
        print(format_markdown(report))
    else:
        print(format_terminal(report, color=False if args.no_color else None))

    failed = False
    if args.fail_on == "error" and report.error_count > 0:
        failed = True
    elif args.fail_on == "warning" and (report.error_count > 0 or report.warning_count > 0):
        failed = True
    if args.min_score is not None and report.score < args.min_score:
        failed = True

    return 1 if failed else 0
