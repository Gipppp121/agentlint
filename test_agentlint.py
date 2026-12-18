"""Comprehensive test suite for agentlint (rules AL001-AL012, fixer, formatters, CLI)."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from agentlint import RULE_REGISTRY, analyze_repo, fix_repo
from agentlint.cli import main as cli_main
from agentlint.formatters import format_json, format_markdown, format_sarif, format_terminal
from agentlint.tokenizer import estimate_tokens

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = REPO_ROOT / "examples"


class TestTokenizer(unittest.TestCase):
    def test_estimate_tokens_basic(self) -> None:
        self.assertEqual(estimate_tokens(""), 0)
        tokens = estimate_tokens("Run pytest before committing changes to src/main.py.")
        self.assertGreater(tokens, 6)
        self.assertLess(tokens, 25)


class TestRules(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="agentlint_test_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, rel: str, content: str) -> Path:
        p = self.tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return p

    def test_registry_has_12_rules(self) -> None:
        self.assertEqual(len(RULE_REGISTRY), 12)
        for i in range(1, 13):
            self.assertIn(f"AL{i:03d}", RULE_REGISTRY)

    def test_al001_budget_exceeded(self) -> None:
        big_text = "# AGENTS.md\n" + ("- Check module behavior in detail.\n" * 120)
        self._write("AGENTS.md", big_text)
        report = analyze_repo(self.tmp, file_budget=150, total_budget=200)
        rules = {f.rule for f in report.all_findings}
        self.assertIn("AL001", rules)

    def test_al002_dead_path_and_live_path(self) -> None:
        self._write("src/real.py", "x = 1\n")
        self._write(
            "AGENTS.md",
            "# AGENTS.md\n- Edit `src/real.py` and `src/missing.py`.\n- Run `pytest`.\n",
        )
        report = analyze_repo(self.tmp)
        al002 = [f for f in report.all_findings if f.rule == "AL002"]
        self.assertEqual(len(al002), 1)
        self.assertIn("src/missing.py", al002[0].message)

    def test_al003_dead_npm_and_make_scripts(self) -> None:
        self._write("package.json", json.dumps({"scripts": {"test": "vitest"}}))
        self._write("Makefile", "build:\n\techo ok\n")
        self._write(
            "AGENTS.md",
            "# AGENTS.md\n- Run `npm run test`, `npm run ghost`, `make build`, and `make nonexistent`.\n",
        )
        report = analyze_repo(self.tmp)
        al003 = [f for f in report.all_findings if f.rule == "AL003"]
        self.assertEqual(len(al003), 2)

    def test_al004_contradictions_single_and_cross_file(self) -> None:
        self._write("AGENTS.md", "# AGENTS.md\n- Always use tabs for indentation.\n- Always use spaces for indentation.\n")
        self._write("CLAUDE.md", "# CLAUDE.md\n- Never modify existing tests.\n")
        report = analyze_repo(self.tmp)
        al004 = [f for f in report.all_findings if f.rule == "AL004"]
        self.assertGreaterEqual(len(al004), 1)

    def test_al005_duplicates_and_al006_filler_and_fixer(self) -> None:
        self._write(
            "AGENTS.md",
            "# AGENTS.md\n"
            "- Write clean, maintainable code.\n"
            "- Follow best practices.\n"
            "- Run pytest before merging any PR.\n"
            "- Run pytest before merging any PR.\n",
        )
        report = analyze_repo(self.tmp)
        rules = [f.rule for f in report.all_findings]
        self.assertIn("AL005", rules)
        self.assertEqual(rules.count("AL006"), 2)

        dry = fix_repo(self.tmp, apply=False)
        self.assertEqual(dry.changed_files, 1)
        self.assertGreater(dry.total_tokens_saved, 0)

        applied = fix_repo(self.tmp, apply=True)
        self.assertTrue(applied.applied)
        after = analyze_repo(self.tmp)
        after_rules = {f.rule for f in after.all_findings}
        self.assertNotIn("AL005", after_rules)
        self.assertNotIn("AL006", after_rules)

    def test_al007_missing_verification(self) -> None:
        self._write("tests/test_app.py", "def test_ok(): assert True\n")
        self._write("AGENTS.md", "# AGENTS.md\n- Keep functions under 40 lines.\n")
        report = analyze_repo(self.tmp)
        self.assertIn("AL007", {f.rule for f in report.all_findings})

    def test_al008_missing_boundaries_and_al009_wall_of_text(self) -> None:
        wall = " ".join(["architecture"] * 130)
        filler_rules = "\n".join([f"- Configure service worker stage {i} with timeout {i}0ms." for i in range(45)])
        self._write("AGENTS.md", f"# AGENTS.md\n\n{wall}\n\n{filler_rules}\n")
        report = analyze_repo(self.tmp)
        rules = {f.rule for f in report.all_findings}
        self.assertIn("AL008", rules)
        self.assertIn("AL009", rules)

    def test_al010_cross_file_drift_and_delegation(self) -> None:
        self._write("AGENTS.md", "# AGENTS.md\n- Run pytest.\n")
        self._write("CLAUDE.md", "# CLAUDE.md\n- Use black formatting.\n")
        report = analyze_repo(self.tmp)
        self.assertIn("AL010", {f.rule for f in report.all_findings})

        self._write("CLAUDE.md", "@AGENTS.md\n")
        report2 = analyze_repo(self.tmp)
        self.assertNotIn("AL010", {f.rule for f in report2.all_findings})

    def test_al011_secret_and_local_path_leak(self) -> None:
        fake_key = "sk-" + "a1b2c3d4e5f6g7h8i9j0k1l2"
        self._write(
            "AGENTS.md",
            f"# AGENTS.md\n- Export API_KEY={fake_key}\n- Load fixtures from /Users/jane/fixtures/\n",
        )
        report = analyze_repo(self.tmp)
        al011 = [f for f in report.all_findings if f.rule == "AL011"]
        self.assertEqual(len(al011), 2)

    def test_al012_skill_frontmatter(self) -> None:
        self._write("skills/bad/SKILL.md", "# No frontmatter\nDo things.\n")
        self._write(
            "skills/good/SKILL.md",
            "---\nname: good\ndescription: Run database schema checks.\n---\n# Good\n",
        )
        report = analyze_repo(self.tmp)
        al012 = [f for f in report.all_findings if f.rule == "AL012"]
        self.assertEqual(len(al012), 1)
        self.assertEqual(al012[0].file, "skills/bad/SKILL.md")


class TestExamplesAndCLI(unittest.TestCase):
    def test_clean_example_scores_100(self) -> None:
        report = analyze_repo(EXAMPLES / "clean-repo")
        self.assertEqual(report.score, 100)
        self.assertEqual(report.grade, "A")
        self.assertEqual(len(report.all_findings), 0)

    def test_bloated_example_detects_real_issues(self) -> None:
        report = analyze_repo(EXAMPLES / "bloated-repo")
        self.assertLess(report.score, 40)
        rules = {f.rule for f in report.all_findings}
        for expected in ("AL002", "AL003", "AL004", "AL005", "AL006", "AL010", "AL011", "AL012"):
            self.assertIn(expected, rules)

    def test_formatters_and_cli_exit_codes(self) -> None:
        report = analyze_repo(EXAMPLES / "bloated-repo")
        self.assertIn("agentlint", format_terminal(report, color=False))
        parsed_json = json.loads(format_json(report))
        self.assertEqual(parsed_json["score"], report.score)
        parsed_sarif = json.loads(format_sarif(report))
        self.assertEqual(parsed_sarif["version"], "2.1.0")
        self.assertGreater(len(parsed_sarif["runs"][0]["results"]), 0)
        self.assertIn("## agentlint Report", format_markdown(report))

        self.assertEqual(cli_main(["check", str(EXAMPLES / "clean-repo"), "--no-color"]), 0)
        self.assertEqual(cli_main(["check", str(EXAMPLES / "bloated-repo"), "--no-color"]), 1)
        self.assertEqual(cli_main(["rules"]), 0)


if __name__ == "__main__":
    unittest.main()
