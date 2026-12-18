"""Static analysis rules AL001-AL012 for agent instruction files and Agent Skills."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .models import Finding, RuleMeta, Severity
from .tokenizer import estimate_tokens

RULE_REGISTRY: dict[str, RuleMeta] = {
    "AL001": RuleMeta("AL001", "context-budget-exceeded", "BUDGET", Severity.WARNING, "Instruction file or total startup context exceeds recommended token budget."),
    "AL002": RuleMeta("AL002", "dead-path-reference", "INTEGRITY", Severity.ERROR, "Backticked file or directory path does not exist in the repository."),
    "AL003": RuleMeta("AL003", "dead-script-reference", "INTEGRITY", Severity.ERROR, "Referenced npm/yarn/pnpm script or Makefile target does not exist."),
    "AL004": RuleMeta("AL004", "contradictory-directives", "INTEGRITY", Severity.ERROR, "Conflicting directives give the agent opposing instructions."),
    "AL005": RuleMeta("AL005", "duplicate-rule", "BUDGET", Severity.WARNING, "Duplicate or near-duplicate instruction bullet wastes startup tokens.", fixable=True),
    "AL006": RuleMeta("AL006", "zero-signal-filler", "CLARITY", Severity.WARNING, "Generic platitude consumes tokens without adding actionable constraints.", fixable=True),
    "AL007": RuleMeta("AL007", "missing-verification-loop", "CLARITY", Severity.WARNING, "Repository has tests or build tooling, but instructions specify no verify command."),
    "AL008": RuleMeta("AL008", "missing-boundaries", "CLARITY", Severity.INFO, "Large instruction file has no explicit do-not boundaries or guardrails."),
    "AL009": RuleMeta("AL009", "unstructured-wall-of-text", "CLARITY", Severity.INFO, "Dense prose paragraph (>120 words) without headings or bullet points."),
    "AL010": RuleMeta("AL010", "cross-file-drift", "SYNC", Severity.WARNING, "Multiple root agent files exist without delegating to a single source of truth."),
    "AL011": RuleMeta("AL011", "secret-or-local-path-leak", "SAFETY", Severity.ERROR, "Hardcoded API credential or personal local machine path found in instructions."),
    "AL012": RuleMeta("AL012", "skill-frontmatter-invalid", "INTEGRITY", Severity.ERROR, "SKILL.md is missing valid YAML frontmatter or exceeds skill index description budget."),
}

_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+(.+)$")
_CODE_FENCE_RE = re.compile(r"^\s*(?:```|~~~)")

_PATH_EXTS = (
    ".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs",
    ".go", ".rs", ".java", ".rb", ".php", ".c", ".cpp", ".h",
    ".sh", ".bash", ".zsh", ".ps1",
    ".json", ".toml", ".yaml", ".yml", ".ini", ".cfg", ".env.example",
    ".md", ".txt", ".sql", ".html", ".css", ".scss", ".mdc",
)

_KNOWN_TOOL_PREFIXES = (
    "npm ", "pnpm ", "yarn ", "npx ", "uv ", "pip ", "python", "pytest",
    "node ", "make ", "cargo ", "go ", "git ", "docker ", "bash ", "sh ",
    "curl ", "http://", "https://", "ssh://", "mailto:", "@", "$", "--", "-",
)

_NPM_SCRIPT_RE = re.compile(r"\b(?:npm\s+run|pnpm\s+run|yarn\s+run)\s+([A-Za-z0-9:_-]+)")
_MAKE_TARGET_RE = re.compile(r"\bmake\s+([A-Za-z0-9_.-]+)")

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("OpenAI-style API key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("GitHub personal access token", re.compile(r"\b(?:ghp|gho|ghu|ghs)_[A-Za-z0-9]{20,}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{15,}\b")),
    ("AWS access key ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b")),
)

_LOCAL_PATH_RE = re.compile(r"(?:/Users/[A-Za-z0-9._-]+/|/home/(?!box\b|runner\b|ubuntu\b|user\b)[A-Za-z0-9._-]+/|[A-Z]:\\Users\\[A-Za-z0-9._-]+\\)")

FILLER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:always\s+)?write\s+(?:clean|good|high[- ]quality|maintainable|readable|modular)(?:,\s*(?:clean|good|high[- ]quality|maintainable|readable|modular))*(?:\s+and\s+(?:clean|good|high[- ]quality|maintainable|readable|modular))?\s+code\.?$", re.I),
    re.compile(r"^(?:always\s+)?follow\s+(?:industry\s+|coding\s+)?best\s+practices\.?$", re.I),
    re.compile(r"^be\s+(?:helpful|accurate|concise|thorough|careful|professional)(?:,?\s+(?:and\s+)?(?:helpful|accurate|concise|thorough|careful|professional))*\.?$", re.I),
    re.compile(r"^think\s+(?:carefully|step\s+by\s+step|deeply)(?:\s+before\s+(?:answering|acting|coding))?\.?$", re.I),
    re.compile(r"^(?:always\s+)?ensure\s+(?:high|top)\s+quality(?:\s+output|\s+code|\s+results)?\.?$", re.I),
    re.compile(r"^(?:always\s+)?keep\s+(?:the\s+)?code\s+(?:clean|simple|modular|readable)(?:\s+and\s+(?:clean|simple|modular|readable))*\.?$", re.I),
    re.compile(r"^do\s+your\s+best(?:\s+work)?\.?$", re.I),
    re.compile(r"^make\s+sure\s+everything\s+works(?:\s+properly|\s+correctly)?\.?$", re.I),
)

_CONTRADICTION_PAIRS: tuple[tuple[str, re.Pattern[str], str, re.Pattern[str], str], ...] = (
    (
        "confirmation behavior",
        re.compile(r"\b(?:always\s+ask|ask\s+(?:for\s+)?(?:permission|confirmation)|confirm\s+with\s+(?:the\s+)?user\s+before)\b", re.I),
        "asks before acting",
        re.compile(r"\b(?:never\s+ask(?:\s+for\s+confirmation)?|do\s+not\s+ask\s+before|proceed\s+without\s+asking|act\s+autonomously\s+without\s+confirming)\b", re.I),
        "forbids asking before acting",
    ),
    (
        "test modification",
        re.compile(r"\b(?:never\s+(?:modify|edit|change|touch)\s+(?:existing\s+)?tests|do\s+not\s+(?:modify|edit|change)\s+tests)\b", re.I),
        "forbids modifying tests",
        re.compile(r"\b(?:always\s+(?:update|modify|edit)\s+(?:the\s+)?tests|update\s+existing\s+tests\s+whenever)\b", re.I),
        "requires updating tests",
    ),
    (
        "indentation style",
        re.compile(r"\b(?:always\s+use\s+tabs|indent\s+with\s+tabs|use\s+tabs\s+for\s+indentation)\b", re.I),
        "requires tabs",
        re.compile(r"\b(?:always\s+use\s+spaces|indent\s+with\s+(?:\d+\s+)?spaces|use\s+(?:\d+\s+)?spaces\s+for\s+indentation)\b", re.I),
        "requires spaces",
    ),
    (
        "code comments",
        re.compile(r"\b(?:never\s+(?:add|write)\s+comments|do\s+not\s+(?:add|write)\s+comments|no\s+comments\s+in\s+code)\b", re.I),
        "forbids comments",
        re.compile(r"\b(?:comment\s+every\s+(?:function|method|block)|always\s+(?:add|write)\s+(?:detailed\s+)?comments)\b", re.I),
        "requires comments everywhere",
    ),
    (
        "git commits",
        re.compile(r"\b(?:never\s+(?:run\s+)?git\s+commit|never\s+commit\s+(?:changes|automatically)|do\s+not\s+commit)\b", re.I),
        "forbids committing",
        re.compile(r"\b(?:always\s+commit\s+(?:your\s+)?changes|auto[- ]commit\s+after)\b", re.I),
        "requires auto-committing",
    ),
)

_STOPWORDS = frozenset({"the", "a", "an", "to", "of", "in", "for", "on", "with", "and", "or", "is", "are", "be", "that", "this", "it"})

_VERIFY_KEYWORDS = (
    "pytest", "unittest", "npm test", "npm run test", "pnpm test", "yarn test",
    "vitest", "jest", "cargo test", "go test", "make test", "make check",
    "ruff", "eslint", "mypy", "tsc", "flake8", "typecheck", "bun test",
)

_BOUNDARY_KEYWORDS = (
    "never ", "do not ", "don't ", "must not ", "avoid ", "forbidden",
    "## boundaries", "## constraints", "## rules", "## do not", "## guardrails",
)


def _strip_code_fences(lines: list[str]) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    in_fence = False
    for idx, line in enumerate(lines, start=1):
        if _CODE_FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append((idx, line))
    return out


def normalize_bullet(text: str) -> list[str]:
    cleaned = re.sub(r"[`*_~]", "", text.lower())
    tokens = re.findall(r"[a-z0-9_/-]+", cleaned)
    return [t for t in tokens if t not in _STOPWORDS]


def is_filler_bullet(text: str) -> bool:
    stripped = re.sub(r"[`*_~]", "", text).strip()
    return any(pat.match(stripped) for pat in FILLER_PATTERNS)


def _looks_like_repo_path(candidate: str) -> bool:
    c = candidate.strip()
    if not c or " " in c or len(c) > 120:
        return False
    if any(c.startswith(prefix) for prefix in _KNOWN_TOOL_PREFIXES):
        return False
    if any(ch in c for ch in ("*", "?", "<", ">", "{", "}", "$", "|", "=", ":", '"', "'")):
        return False
    if c.startswith("/") or c.startswith("~") or c.startswith(".."):
        return False
    if c in {".", "./"}:
        return False
    if "/" in c:
        parts = [p for p in c.split("/") if p]
        if not parts:
            return False
        if c.endswith(_PATH_EXTS) or c.endswith("/"):
            return True
        if parts[0] in {"src", "lib", "app", "tests", "test", "scripts", "docs", "config", "packages", "cmd", "internal", "pkg", "skills", "assets", ".github", ".cursor", ".claude", "examples"}:
            return True
        return False
    return c.endswith(_PATH_EXTS) and not c.startswith(".")


def check_budget(rel_path: str, tokens: int, file_limit: int) -> list[Finding]:
    if tokens <= file_limit:
        return []
    over_pct = int(round(((tokens - file_limit) / max(1, file_limit)) * 100))
    return [
        Finding(
            rule="AL001",
            severity=Severity.WARNING,
            category="BUDGET",
            file=rel_path,
            line=1,
            message=f"File uses ~{tokens:,} tokens ({over_pct}% over {file_limit:,}-token startup budget).",
            suggestion="Move deep reference docs to linked files and keep startup instructions under the budget.",
        )
    ]


def check_dead_paths(root: Path, file_path: Path, rel_path: str, lines: list[str]) -> list[Finding]:
    findings: list[Finding] = []
    seen_paths: set[str] = set()
    for line_no, line in _strip_code_fences(lines):
        for match in _INLINE_CODE_RE.finditer(line):
            raw = match.group(1).strip()
            if not _looks_like_repo_path(raw) or raw in seen_paths:
                continue
            target = raw.lstrip("./")
            exists = (root / target).exists() or (file_path.parent / target).exists()
            if not exists:
                seen_paths.add(raw)
                findings.append(
                    Finding(
                        rule="AL002",
                        severity=Severity.ERROR,
                        category="INTEGRITY",
                        file=rel_path,
                        line=line_no,
                        message=f"Referenced path `{raw}` does not exist in the repository.",
                        suggestion=f"Update or remove `{raw}` so the agent does not waste turns searching for it.",
                        excerpt=line.strip()[:120],
                    )
                )
    return findings


def _load_package_scripts(root: Path) -> set[str] | None:
    pkg = root / "package.json"
    if not pkg.is_file():
        return None
    try:
        data = json.loads(pkg.read_text(encoding="utf-8"))
        scripts = data.get("scripts")
        if isinstance(scripts, dict):
            return set(scripts.keys())
    except Exception:
        return None
    return set()


def _load_make_targets(root: Path) -> set[str] | None:
    mk = root / "Makefile"
    if not mk.is_file():
        return None
    targets: set[str] = set()
    try:
        for line in mk.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = re.match(r"^([A-Za-z0-9_.-]+)\s*:", line)
            if m and not m.group(1).startswith("."):
                targets.add(m.group(1))
    except Exception:
        return None
    return targets


def check_dead_scripts(root: Path, rel_path: str, lines: list[str]) -> list[Finding]:
    findings: list[Finding] = []
    pkg_scripts = _load_package_scripts(root)
    make_targets = _load_make_targets(root)
    seen: set[str] = set()
    for idx, line in enumerate(lines, start=1):
        if pkg_scripts is not None:
            for m in _NPM_SCRIPT_RE.finditer(line):
                script = m.group(1)
                key = f"npm:{script}"
                if script not in pkg_scripts and key not in seen:
                    seen.add(key)
                    findings.append(
                        Finding(
                            rule="AL003",
                            severity=Severity.ERROR,
                            category="INTEGRITY",
                            file=rel_path,
                            line=idx,
                            message=f"Referenced script `{script}` is not defined in package.json.",
                            suggestion=f"Define `{script}` in package.json or replace it with an existing script.",
                            excerpt=line.strip()[:120],
                        )
                    )
        if make_targets is not None:
            for m in _MAKE_TARGET_RE.finditer(line):
                target = m.group(1)
                key = f"make:{target}"
                if target not in make_targets and key not in seen:
                    seen.add(key)
                    findings.append(
                        Finding(
                            rule="AL003",
                            severity=Severity.ERROR,
                            category="INTEGRITY",
                            file=rel_path,
                            line=idx,
                            message=f"Referenced Makefile target `make {target}` does not exist.",
                            suggestion=f"Add target `{target}` to Makefile or update the instruction.",
                            excerpt=line.strip()[:120],
                        )
                    )
    return findings


def check_contradictions_in_file(rel_path: str, lines: list[str]) -> list[Finding]:
    findings: list[Finding] = []
    plain = _strip_code_fences(lines)
    for topic, pat_a, label_a, pat_b, label_b in _CONTRADICTION_PAIRS:
        hit_a: tuple[int, str] | None = None
        hit_b: tuple[int, str] | None = None
        for line_no, line in plain:
            if pat_b.search(line):
                if hit_b is None:
                    hit_b = (line_no, line.strip())
            elif hit_a is None and pat_a.search(line):
                hit_a = (line_no, line.strip())
        if hit_a and hit_b:
            findings.append(
                Finding(
                    rule="AL004",
                    severity=Severity.ERROR,
                    category="INTEGRITY",
                    file=rel_path,
                    line=hit_b[0],
                    message=f"Contradictory {topic}: line {hit_a[0]} ({label_a}) conflicts with line {hit_b[0]} ({label_b}).",
                    suggestion=f"Keep one clear rule for {topic} and remove the conflicting instruction.",
                    excerpt=hit_b[1][:120],
                )
            )
    return findings


def check_duplicates_and_filler(rel_path: str, lines: list[str]) -> list[Finding]:
    findings: list[Finding] = []
    seen_bullets: list[tuple[int, str, list[str]]] = []
    for line_no, line in _strip_code_fences(lines):
        m = _BULLET_RE.match(line)
        if not m:
            continue
        body = m.group(1).strip()
        if is_filler_bullet(body):
            findings.append(
                Finding(
                    rule="AL006",
                    severity=Severity.WARNING,
                    category="CLARITY",
                    file=rel_path,
                    line=line_no,
                    message=f'Zero-signal filler bullet: "{body[:80]}".',
                    suggestion="Remove generic platitudes or replace with a concrete, verifiable repo rule.",
                    excerpt=line.strip()[:120],
                    fixable=True,
                )
            )
            continue
        tokens = normalize_bullet(body)
        if len(tokens) < 3:
            continue
        tok_set = set(tokens)
        for prev_line, _prev_body, prev_tokens in seen_bullets:
            prev_set = set(prev_tokens)
            exact = tokens == prev_tokens
            union = len(tok_set | prev_set)
            jaccard = len(tok_set & prev_set) / union if union else 0.0
            if exact or (len(tokens) >= 5 and jaccard >= 0.78):
                findings.append(
                    Finding(
                        rule="AL005",
                        severity=Severity.WARNING,
                        category="BUDGET",
                        file=rel_path,
                        line=line_no,
                        message=f"Duplicate rule repeats line {prev_line}.",
                        suggestion="Remove the duplicate bullet to save startup context tokens.",
                        excerpt=line.strip()[:120],
                        fixable=True,
                    )
                )
                break
        else:
            seen_bullets.append((line_no, body, tokens))
    return findings


def check_boundaries(rel_path: str, kind: str, text: str, tokens: int) -> list[Finding]:
    if kind == "skill" or tokens < 350:
        return []
    lower = text.lower()
    if any(kw in lower for kw in _BOUNDARY_KEYWORDS):
        return []
    return [
        Finding(
            rule="AL008",
            severity=Severity.INFO,
            category="CLARITY",
            file=rel_path,
            line=1,
            message=f"Large instruction file ({tokens:,} tokens) has no explicit boundaries or do-not guardrails.",
            suggestion="Add a short 'Boundaries' section stating what the agent must not modify or run.",
        )
    ]


def check_wall_of_text(rel_path: str, lines: list[str]) -> list[Finding]:
    findings: list[Finding] = []
    para_start: int | None = None
    para_words = 0

    def flush() -> None:
        nonlocal para_start, para_words
        if para_start is not None and para_words >= 120:
            findings.append(
                Finding(
                    rule="AL009",
                    severity=Severity.INFO,
                    category="CLARITY",
                    file=rel_path,
                    line=para_start,
                    message=f"Unstructured prose paragraph ({para_words} words) reduces instruction adherence.",
                    suggestion="Break dense prose into short imperative bullet rules under a clear heading.",
                )
            )
        para_start = None
        para_words = 0

    in_fence = False
    for idx, line in enumerate(lines, start=1):
        if _CODE_FENCE_RE.match(line):
            flush()
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        s = line.strip()
        if not s or s.startswith(("#", "-", "*", "+", ">", "|")) or re.match(r"^\d+\.", s):
            flush()
            continue
        if para_start is None:
            para_start = idx
        para_words += len(s.split())
    flush()
    return findings


def check_secrets_and_local_paths(rel_path: str, lines: list[str]) -> list[Finding]:
    findings: list[Finding] = []
    for idx, line in enumerate(lines, start=1):
        for label, pat in _SECRET_PATTERNS:
            if pat.search(line):
                findings.append(
                    Finding(
                        rule="AL011",
                        severity=Severity.ERROR,
                        category="SAFETY",
                        file=rel_path,
                        line=idx,
                        message=f"Possible hardcoded {label} detected in instruction file.",
                        suggestion="Remove the credential immediately, rotate it, and reference an environment variable instead.",
                    )
                )
        m = _LOCAL_PATH_RE.search(line)
        if m:
            findings.append(
                Finding(
                    rule="AL011",
                    severity=Severity.ERROR,
                    category="SAFETY",
                    file=rel_path,
                    line=idx,
                    message=f"Hardcoded personal machine path `{m.group(0)}` found in instruction file.",
                    suggestion="Use repository-relative paths or environment variables so instructions work on every machine.",
                    excerpt=line.strip()[:120],
                )
            )
    return findings


def check_skill_frontmatter(rel_path: str, kind: str, text: str) -> list[Finding]:
    if kind != "skill":
        return []
    findings: list[Finding] = []
    if not text.startswith("---"):
        findings.append(
            Finding(
                rule="AL012",
                severity=Severity.ERROR,
                category="INTEGRITY",
                file=rel_path,
                line=1,
                message="SKILL.md is missing YAML frontmatter (`---` block with `name` and `description`).",
                suggestion="Add YAML frontmatter with concise `name` and `description` fields.",
            )
        )
        return findings
    parts = text.split("---", 2)
    if len(parts) < 3:
        findings.append(
            Finding(
                rule="AL012",
                severity=Severity.ERROR,
                category="INTEGRITY",
                file=rel_path,
                line=1,
                message="SKILL.md has an unclosed YAML frontmatter block.",
                suggestion="Close the YAML frontmatter with a matching `---` line.",
            )
        )
        return findings
    fm = parts[1]
    name_m = re.search(r"(?m)^name\s*:\s*(.+)$", fm)
    desc_m = re.search(r"(?m)^description\s*:\s*(.+)$", fm)
    if not name_m or not name_m.group(1).strip():
        findings.append(
            Finding(
                rule="AL012",
                severity=Severity.ERROR,
                category="INTEGRITY",
                file=rel_path,
                line=2,
                message="SKILL.md frontmatter is missing a `name` field.",
                suggestion="Add `name: your-skill-name` to the YAML frontmatter.",
            )
        )
    if not desc_m or not desc_m.group(1).strip():
        findings.append(
            Finding(
                rule="AL012",
                severity=Severity.ERROR,
                category="INTEGRITY",
                file=rel_path,
                line=2,
                message="SKILL.md frontmatter is missing a `description` field.",
                suggestion="Add a concise `description:` stating when the agent should load this skill.",
            )
        )
    else:
        desc_text = desc_m.group(1).strip().strip("\"'")
        desc_tokens = estimate_tokens(desc_text)
        if desc_tokens > 150:
            findings.append(
                Finding(
                    rule="AL012",
                    severity=Severity.WARNING,
                    category="BUDGET",
                    file=rel_path,
                    line=2,
                    message=f"SKILL.md frontmatter description uses ~{desc_tokens} tokens (recommended <=150).",
                    suggestion="Skill descriptions are injected into every turn's skill index; keep them under 150 tokens.",
                )
            )
    return findings


def _repo_has_tests(root: Path) -> bool:
    if (root / "tests").is_dir() or (root / "test").is_dir():
        return True
    if (root / "pytest.ini").is_file() or (root / "Cargo.toml").is_file() or (root / "go.mod").is_file():
        return True
    pkg = _load_package_scripts(root)
    if pkg and any(k in pkg for k in ("test", "lint", "typecheck", "check")):
        return True
    return False


def check_cross_file_rules(
    root: Path,
    file_texts: dict[str, tuple[str, str]],
    total_tokens: int,
    total_limit: int,
) -> list[Finding]:
    findings: list[Finding] = []
    if total_tokens > total_limit:
        over_pct = int(round(((total_tokens - total_limit) / max(1, total_limit)) * 100))
        findings.append(
            Finding(
                rule="AL001",
                severity=Severity.WARNING,
                category="BUDGET",
                file="<repo>",
                line=1,
                message=f"Total startup instruction context is ~{total_tokens:,} tokens ({over_pct}% over {total_limit:,}-token budget).",
                suggestion="Consolidate overlapping files and move reference specs out of always-loaded root instructions.",
            )
        )

    root_instruction_texts = [text for _rel, (kind, text) in file_texts.items() if kind != "skill"]
    if root_instruction_texts and _repo_has_tests(root):
        combined_lower = "\n".join(root_instruction_texts).lower()
        if not any(kw in combined_lower for kw in _VERIFY_KEYWORDS):
            findings.append(
                Finding(
                    rule="AL007",
                    severity=Severity.WARNING,
                    category="CLARITY",
                    file="<repo>",
                    line=1,
                    message="Repository has tests/checks, but agent instructions never specify a verification command.",
                    suggestion="Add a 'Verification' section with the exact test/lint command (e.g. `pytest`, `npm test`).",
                )
            )

    root_agents = [
        rel for rel, (kind, _text) in file_texts.items()
        if "/" not in rel and kind in {"agents", "claude", "cursor", "codex", "gemini"}
    ]
    if len(root_agents) >= 2:
        delegated = False
        for rel in root_agents:
            text = file_texts[rel][1]
            others = [o for o in root_agents if o != rel]
            if any(o in text for o in others) and len(text.splitlines()) <= 15:
                delegated = True
                break
        if not delegated:
            findings.append(
                Finding(
                    rule="AL010",
                    severity=Severity.WARNING,
                    category="SYNC",
                    file=", ".join(sorted(root_agents)),
                    line=1,
                    message=f"Multiple independent root agent files ({', '.join(sorted(root_agents))}) risk rule drift and double maintenance.",
                    suggestion="Make AGENTS.md the single source of truth and have sibling files reference `@AGENTS.md`.",
                )
            )

    if len(file_texts) >= 2:
        for topic, pat_a, label_a, pat_b, label_b in _CONTRADICTION_PAIRS:
            hit_a: tuple[str, int] | None = None
            hit_b: tuple[str, int] | None = None
            for rel, (_kind, text) in file_texts.items():
                for line_no, line in _strip_code_fences(text.splitlines()):
                    if pat_b.search(line):
                        if hit_b is None:
                            hit_b = (rel, line_no)
                    elif hit_a is None and pat_a.search(line):
                        hit_a = (rel, line_no)
            if hit_a and hit_b and hit_a[0] != hit_b[0]:
                findings.append(
                    Finding(
                        rule="AL004",
                        severity=Severity.ERROR,
                        category="INTEGRITY",
                        file=hit_b[0],
                        line=hit_b[1],
                        message=f"Cross-file contradiction on {topic}: {hit_a[0]}:{hit_a[1]} ({label_a}) conflicts with {hit_b[0]}:{hit_b[1]} ({label_b}).",
                        suggestion="Reconcile both files or consolidate into a single canonical AGENTS.md.",
                    )
                )

        global_bullets: dict[tuple[str, ...], tuple[str, int]] = {}
        cross_dup_count = 0
        for rel, (_kind, text) in sorted(file_texts.items()):
            for line_no, line in _strip_code_fences(text.splitlines()):
                m = _BULLET_RE.match(line)
                if not m:
                    continue
                norm = tuple(normalize_bullet(m.group(1)))
                if len(norm) < 5:
                    continue
                if norm in global_bullets and global_bullets[norm][0] != rel:
                    orig_file, orig_line = global_bullets[norm]
                    cross_dup_count += 1
                    if cross_dup_count <= 5:
                        findings.append(
                            Finding(
                                rule="AL005",
                                severity=Severity.WARNING,
                                category="BUDGET",
                                file=rel,
                                line=line_no,
                                message=f"Rule duplicates {orig_file}:{orig_line}.",
                                suggestion="Deduplicate shared rules into one canonical instruction file.",
                                excerpt=line.strip()[:120],
                            )
                        )
                else:
                    global_bullets[norm] = (rel, line_no)

    return findings
