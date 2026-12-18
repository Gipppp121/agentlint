<div align="center">

<img alt="agentlint — Static analyzer, token-budget profiler, and auto-fixer for AGENTS.md, CLAUDE.md, .cursorrules, and SKILL.md" src="assets/cover.png" width="100%">

<br/>

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-111317?style=flat-square)](pyproject.toml)
[![Dependencies: Zero](https://img.shields.io/badge/dependencies-zero-16794B?style=flat-square)](pyproject.toml)
[![Rules: 12](https://img.shields.io/badge/rules-12_(AL001--AL012)-111317?style=flat-square)](#-built-in-rules)
[![Output: Text · JSON · SARIF · MD](https://img.shields.io/badge/output-Text_%C2%B7_JSON_%C2%B7_SARIF_%C2%B7_MD-111317?style=flat-square)](#-ci--output-formats)
[![License: MIT](https://img.shields.io/badge/license-MIT-111317?style=flat-square)](LICENSE)

</div>

---

**agentlint** is a zero-dependency static analyzer, token-budget profiler, and auto-fixer for AI coding agent instruction files: `AGENTS.md`, `CLAUDE.md`, `CODEX.md`, `GEMINI.md`, `.cursorrules`, `.cursor/rules/*.mdc`, `.github/copilot-instructions.md`, and `**/SKILL.md`.

Every turn your coding agent runs, it pays the token and attention tax of every instruction file in your repository. Over time, those files silently rot: deleted file paths stay referenced, `npm` scripts get renamed, `CLAUDE.md` drifts from `AGENTS.md`, opposing rules cancel each other out, and generic filler burns startup context. **agentlint** catches those bugs locally and in CI before your agent wastes turns on them.

## Quickstart

No API keys. No third-party packages. Runs on Python 3.10+.

```bash
git clone https://github.com/Gipppp121/agentlint.git
cd agentlint

# Audit any repository (or try the included examples)
python3 -m agentlint check examples/bloated-repo
python3 -m agentlint check examples/clean-repo

# Preview safe auto-fixes (deduplicate rules + strip zero-signal filler)
python3 -m agentlint fix examples/bloated-repo
```

Or install the `agentlint` CLI globally in editable mode:

```bash
pip install -e .
agentlint .
```

## Real Output

Running `python3 -m agentlint check examples/bloated-repo --no-color`:

```text
agentlint 0.1.0  .../agentlint/examples/bloated-repo
────────────────────────────────────────────────────────────────────────
Score: 0/100 (F)   Files: 3   Startup Context: 228 tok / 3,500   Issues: 7 err, 8 warn, 0 info

STARTUP CONTEXT PROFILE
FILE                                 KIND      LINES   TOKENS  BUDGET
AGENTS.md                            agents       13      151  ██░░░░░░░░░░░░░░  10%
CLAUDE.md                            claude        7       62  █░░░░░░░░░░░░░░░   4%
skills/deploy/SKILL.md               skill         3       15  ░░░░░░░░░░░░░░░░   1%

ESTIMATED STARTUP CONTEXT COST (PER 1,000 AGENT TURNS)
  GPT-6.3 Astra        uncached $   0.57   prompt-cached $  0.06
  Claude Sonnet 4.6    uncached $   0.68   prompt-cached $  0.07
  Claude Opus 4.6      uncached $   3.42   prompt-cached $  0.34
  Gemini 3 Pro         uncached $   0.28   prompt-cached $  0.03

DIAGNOSTICS (15)
  ERROR   AL004  AGENTS.md:6
          Contradictory indentation style: line 13 (requires tabs) conflicts with line 6 (requires spaces).
  ERROR   AL002  AGENTS.md:7
          Referenced path `src/legacy_auth.ts` does not exist in the repository.
  ERROR   AL003  AGENTS.md:9
          Referenced script `lint:legacy` is not defined in package.json.
  ERROR   AL011  AGENTS.md:10
          Hardcoded personal machine path `/Users/alex/` found in instruction file.
  ERROR   AL004  CLAUDE.md:4
          Cross-file contradiction on confirmation behavior: AGENTS.md:8 (asks before acting) conflicts with CLAUDE.md:4 (forbids asking before acting).
  ERROR   AL012  skills/deploy/SKILL.md:1
          SKILL.md is missing YAML frontmatter (`---` block with `name` and `description`).
...
Tip: 5 issue(s) can be auto-cleaned with `agentlint fix --apply`.
```

Running `python3 -m agentlint fix examples/bloated-repo --no-diff`:

```text
agentlint fix — DRY RUN (pass --apply to write)
────────────────────────────────────────────────────────────────
  AGENTS.md: 151 -> 108 tok (-43 tok, -28.5%) | removed 1 duplicate(s), 3 filler
  CLAUDE.md: 62 -> 56 tok (-6 tok, -9.7%) | removed 0 duplicate(s), 1 filler

Total saved: 49 tokens (-21.5%) across 2 file(s).
```

Running `python3 -m agentlint check examples/clean-repo --no-color`:

```text
Score: 100/100 (A)   Files: 3   Startup Context: 153 tok / 3,500   Issues: 0 err, 0 warn, 0 info
PASS  0 issues found. Instructions are lean and verified.
```

## Built-in Rules

Run `agentlint rules` at any time to inspect the full rule table.

| Code | Severity | Category | Auto-Fix | What it checks |
| --- | --- | --- | :---: | --- |
| `AL001` | warning | `BUDGET` | — | File or total startup context exceeds token budget (`1,500` / `3,500` default). |
| `AL002` | error | `INTEGRITY` | — | Backticked file or directory path does not exist in the repository. |
| `AL003` | error | `INTEGRITY` | — | Referenced `npm`/`pnpm`/`yarn` script or `Makefile` target does not exist. |
| `AL004` | error | `INTEGRITY` | — | Opposing directives conflict within a file or across sibling agent files. |
| `AL005` | warning | `BUDGET` | yes | Exact or near-duplicate bullet rule wastes startup context tokens. |
| `AL006` | warning | `CLARITY` | yes | Zero-signal platitude bullet (e.g., *"write clean code"*, *"follow best practices"*). |
| `AL007` | warning | `CLARITY` | — | Repository has tests/checks, but instructions specify no verification command. |
| `AL008` | info | `CLARITY` | — | Large instruction file (`>=350` tokens) lacks explicit do-not boundaries. |
| `AL009` | info | `CLARITY` | — | Dense prose paragraph (`>=120` words) without headings or bullet points. |
| `AL010` | warning | `SYNC` | — | Multiple independent root agent files (`AGENTS.md`, `CLAUDE.md`, etc.) without `@AGENTS.md` delegation. |
| `AL011` | error | `SAFETY` | — | Hardcoded API key/token or personal local machine path (`/Users/...`, `C:\Users\...`). |
| `AL012` | error | `INTEGRITY` | — | `SKILL.md` missing valid YAML frontmatter (`name`, `description`) or oversized index description (`>150` tokens). |

## CLI Commands & Options

```bash
# Audit current repo (default subcommand)
agentlint [path]

# Custom budgets, ignored rules, and strict CI thresholds
agentlint check . --file-budget 1200 --total-budget 2800 --ignore AL008,AL009 --min-score 85 --fail-on warning

# Preview unified diff of safe auto-fixes (default dry-run)
agentlint fix .

# Apply safe auto-fixes in place
agentlint fix . --apply

# Scaffold a lean starter AGENTS.md
agentlint init .

# Print all 12 rules
agentlint rules
```

## CI & Output Formats

`agentlint` supports four output formats via `--format`:

- `text` — scannable terminal report with per-file budget bars and cost estimates (default).
- `json` — structured report for scripts, dashboards, and agent hooks.
- `sarif` — SARIF 2.1.0 output for native GitHub Code Scanning annotations.
- `markdown` — concise summary table for PR comments.

Example GitHub Actions step:

```yaml
- name: Lint agent instructions
  run: python3 -m agentlint check . --format sarif --fail-on error > agentlint.sarif
```

## Development & Tests

```bash
python3 -m unittest discover -s tests -v
```

All 15 unit and integration tests run in ~25 ms using only the Python standard library.

## License

[MIT](LICENSE)
