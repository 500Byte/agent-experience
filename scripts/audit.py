#!/usr/bin/env python3
"""Read-only Agent Experience (AX) workspace auditor.

Stdlib only (Python >= 3.11). No network, no file writes, no subprocesses.
Exit codes:
  0 - 0 FAIL (and 0 WARN when --strict is set)
  1 - >=1 FAIL (or >=1 WARN when --strict is set)
  2 - CLI usage error or invalid target directory
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import unquote, urlparse

Status = Literal["PASS", "WARN", "FAIL"]

PRUNED_DIRS: frozenset[str] = frozenset(
    {
        "node_modules",
        "vendor",
        ".git",
        "wp-content",
        ".venv",
        "venv",
        "dist",
        "build",
        "target",
        ".next",
        ".nuxt",
        ".cache",
        "drive",
        "coverage",
        "__pycache__",
    }
)

MAX_FILE_BYTES: int = 2 * 1024 * 1024

AGENTS_WARN_LINES = 150
AGENTS_FAIL_LINES = 250
AGENTS_WARN_BYTES = 16 * 1024
AGENTS_FAIL_BYTES = 32 * 1024
CLAUDE_ADAPTER_MAX_LINES = 25

MCP_CONFIG_NAMES = (".mcp.json", "opencode.json", ".cursor/mcp.json")
HOOKS_CONFIG_NAMES = (
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".gemini/config/hooks.json",
)
RULES_DIR_NAMES = (".agents/rules", ".claude/rules", ".cursor/rules")
LOCKFILE_NAMES = (
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "bun.lock",
    "bun.lockb",
    "uv.lock",
    "poetry.lock",
    "pdm.lock",
    "Cargo.lock",
    "go.sum",
    "composer.lock",
)
RUNTIME_PIN_FILES = (
    ".nvmrc",
    ".node-version",
    ".python-version",
    "mise.toml",
    ".tool-versions",
    "rust-toolchain.toml",
    "Dockerfile",
    "docker-compose.yml",
    "compose.yml",
    ".devcontainer/devcontainer.json",
)
HOOK_SCRIPT_RE = re.compile(
    r"""(?:^|[\s"'])(?:\./)?((?:\.claude/hooks|scripts|hooks)/[A-Za-z0-9_./-]+\.(?:sh|py|mjs|cjs|js|ts))"""
)
FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---", re.DOTALL)
YAML_LIST_GLOBS_RE = re.compile(r"(?m)^globs\s*:\s*(?:\[|\s*\n\s*-\s+)")
YAML_PATHS_KEY_RE = re.compile(r"(?m)^paths\s*:")
JSONC_LINE_COMMENT_RE = re.compile(r"(?m)^\s*//.*$")
JSONC_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
REPO_MANIFEST_NAMES = (
    "package.json",
    "pyproject.toml",
    "requirements.txt",
    "Cargo.toml",
    "go.mod",
    "Makefile",
    "justfile",
    "composer.json",
    "manifest",
)

MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)\s]+)\)")
BACKTICK_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_~/$])`([A-Za-z0-9_./-]+\.(?:md|json|ya?ml|sh|php|py|toml))`"
)
PENDING_LINE_RE = re.compile(r"(?i)\bno existe\b|\bpendiente\b")
MD_SECRET_KV_RE = re.compile(
    r"""(?i)\b(?:password|passwd|contrase(?:ñ|n)a|token|secret|api[\s_-]?key)[A-Za-z ]{0,15}[\s`"'*]*[:=][\s`"'*]*([A-Za-z0-9]{4}(?: [A-Za-z0-9]{4}){3,5}|[^\s<>$|"`'{*(]{8,})"""
)
MD_SECRET_TABLE_RE = re.compile(
    r"""(?i)\|\s*[*`"']*(?:password|passwd|contrase(?:ñ|n)a|token|secret|api[\s_-]?key)(?:[ ]+[A-Za-z]{1,12})?[*`"']*\s*\|\s*[*`"']*([A-Za-z0-9]{4}(?: [A-Za-z0-9]{4}){3,5}|[^\s|<>]{8,})"""
)
MD_BEARER_RE = re.compile(
    r"""(?i)\bAuthorization\s*:\s*(?:Basic|Bearer)\s+([^\s`"'<>{}$]{12,})"""
)
WP_APP_PASS_RE = re.compile(r"^[A-Za-z0-9]{4}(?: [A-Za-z0-9]{4}){3,5}$")
SYNTHETIC_MOCK_RE = re.compile(
    r"(?i)^(?:token|test|fake|dummy|mock|sample|demo|secret|password|apikey)[_-]?\d{1,4}$"
)
KNOWN_SECRET_PREFIXES = ("sk-", "pk_", "ghp_", "gho_", "glpat-", "xox", "AKIA", "eyJ", "AIza")
NON_SECRET_EXTS = (
    ".json",
    ".md",
    ".yml",
    ".yaml",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".py",
    ".rs",
    ".sh",
    ".php",
    ".txt",
    ".html",
    ".css",
    ".env",
    ".toml",
)
MCP_TOKEN_RE = re.compile(r"""\b(?:Basic|Bearer)\s+([^\s"',}]+)""")
ENV_PLACEHOLDER_FULL_RE = re.compile(
    r"^(?:\$\{[A-Za-z0-9_.-]+\}|\{env:[A-Za-z0-9_.-]+\}|\$[A-Z_][A-Z0-9_]*)$"
)
MCP_SECRET_KEY_RE = re.compile(
    r"(?i)(?:^|[_-])(?:password|passwd|token|secret|api[_-]?key|apikey|authorization)$"
)
DDEV_HOST_RE = re.compile(r"([A-Za-z0-9_-]+)\.ddev\.site")
DDEV_URL_RE = re.compile(r"https?://([A-Za-z0-9_-]+)\.ddev\.site")
DDEV_NAME_RE = re.compile(r"""^name:\s*["']?([^"'\s#]+)["']?""", re.MULTILINE)
ENV_DB_PREFIX_RE = re.compile(
    r"""^\s*(?:export\s+)?[A-Z_]*(?:DB|TABLE)_PREFIX\s*=\s*["']?([^"'\s#]+)["']?""",
    re.MULTILINE,
)
DB_PREFIX_CONTEXT_RE = re.compile(
    r"(?i)(?:\b(?:db|bd|database|tabla|tablas|table|tables|wp|wordpress|mysql|mariadb|sql)\b.{0,35}(?:prefix|prefijo)|(?:prefix|prefijo).{0,35}\b(?:db|bd|database|tabla|tablas|table|tables|wp|wordpress|mysql|mariadb|sql)\b)"
)
PROD_CONTEXT_RE = re.compile(r"(?i)prod|producci[oó]n|principal|live|servidor")
PREFIX_NEGATION_RE = re.compile(
    r"(?i)(?:^|[¡(\s])(?:no|nunca|never|not|evitar|avoid)\b[^.\n]{0,25}`"
)
PREFIX_TOKEN_RE = re.compile(r"`([a-z][a-z0-9]{1,8}_?)`")

FENCED_CODE_RE = re.compile(r"```[^\n]*\n(.*?)```", re.DOTALL)
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
PKG_RUN_RE = re.compile(r"\b(?:npm|pnpm|yarn|bun)\s+run\s+([A-Za-z0-9:_.-]+)")
PKG_DIRECT_RE = re.compile(r"\b(?:pnpm|yarn)\s+([A-Za-z0-9:_.-]+)")
MAKE_TARGET_RE = re.compile(r"\bmake\s+([A-Za-z0-9_.-]+)")
LOCAL_SCRIPT_RE = re.compile(
    r"(?<![A-Za-z0-9_./~-])(?:\./)?(scripts/[A-Za-z0-9_./-]+\.(?:sh|py|mjs|cjs|js|ts))"
)
MAKEFILE_DEF_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)\s*:(?!=)", re.MULTILINE)
BACKPRESSURE_RE = re.compile(
    r"(?i)\b(?:test|lint|typecheck|check|pytest|ruff|mypy|cargo\s+test|go\s+test|build|audit|verify|vitest|jest|playwright)\b"
)

PKG_BUILTINS: frozenset[str] = frozenset(
    {
        "install",
        "i",
        "ci",
        "add",
        "remove",
        "rm",
        "uninstall",
        "update",
        "up",
        "upgrade",
        "exec",
        "dlx",
        "x",
        "create",
        "init",
        "run",
        "test",
        "start",
        "stop",
        "restart",
        "version",
        "publish",
        "login",
        "logout",
        "whoami",
        "audit",
        "outdated",
        "list",
        "ls",
        "why",
        "pack",
        "link",
        "unlink",
        "config",
        "cache",
        "store",
        "help",
        "info",
        "env",
        "patch",
        "dedupe",
        "prune",
        "rebuild",
        "set",
        "get",
        "workspace",
        "workspaces",
        "filter",
        "fetch",
        "doctor",
        "approve-builds",
        "explain",
        "constraints",
        "import",
        "licenses",
        "stage",
        "bin",
        "node",
    }
)
NEGATED_KB_RE = re.compile(
    r"""(?i)(?:^|[\s(\[¡¿"'—–-])(?:no|sin|nunca|jam[aá]s|prohibido|never|not|without)\b[^.;\n]{0,60}teducas-kb"""
)
HTML_TAG_RE = re.compile(r"<[^>]*>")
MARKUP_STRIP_RE = re.compile(r"[`*_]")


@dataclass
class CheckResult:
    id: str
    profile: str
    status: Status
    message: str
    fix: str = ""
    evidence: list[str] = field(default_factory=list)


@dataclass
class WorkspaceScan:
    root: Path
    md_files: list[Path]
    mcp_configs: list[Path]


def safe_read_text(path: Path) -> str | None:
    """Read a UTF-8 text file safely, skipping broken links, binaries, and >2 MB files."""
    try:
        if not path.is_file():
            return None
        st = path.stat()
        if st.st_size > MAX_FILE_BYTES:
            return None
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw[:4096]:
        return None
    return raw.decode("utf-8", errors="replace")


def rel_str(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def scan_workspace(root: Path) -> WorkspaceScan:
    """Collect versioned markdown files (with pruned dirs) and MCP config files."""
    md_files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in PRUNED_DIRS)
        base = Path(dirpath)
        for fname in sorted(filenames):
            if fname.endswith(".md"):
                p = base / fname
                try:
                    if p.is_file():
                        md_files.append(p)
                except OSError:
                    continue

    mcp_configs: list[Path] = []
    for rel in MCP_CONFIG_NAMES:
        cfg = root / rel
        try:
            if cfg.is_file():
                mcp_configs.append(cfg)
        except OSError:
            continue

    return WorkspaceScan(root=root, md_files=md_files, mcp_configs=mcp_configs)


def has_affirmative_teducas_kb_claim(text: str) -> bool:
    """Return True if text asserts teducas-kb usage (ignoring negations like 'no usa teducas-kb')."""
    for line in text.splitlines():
        if "teducas-kb" not in line.lower():
            continue
        plain = HTML_TAG_RE.sub(" ", MARKUP_STRIP_RE.sub(" ", line))
        if NEGATED_KB_RE.search(plain):
            continue
        if "teducas-kb" in plain.lower():
            return True
    return False


def find_ddev_config(root: Path) -> Path | None:
    """Locate .ddev/config.yaml at root, or unique one at depth <= 4 / repo/ depth <= 5.

    Returns None on multi-client meta-workspaces containing >=2 distinct .ddev/config.yaml files.
    """
    direct = root / ".ddev" / "config.yaml"
    if direct.is_file():
        return direct

    def _collect_limited(start: Path, max_depth: int, follow_root: bool = False) -> list[Path]:
        if not start.exists():
            return []
        found: list[Path] = []
        base_depth = len(start.parts)
        for dirpath, dirnames, filenames in os.walk(
            start, topdown=True, followlinks=follow_root
        ):
            cur = Path(dirpath)
            depth = len(cur.parts) - base_depth
            if depth >= max_depth:
                dirnames[:] = []
            else:
                dirnames[:] = sorted(d for d in dirnames if d not in PRUNED_DIRS)
            if cur.name == ".ddev" and "config.yaml" in filenames:
                cand = cur / "config.yaml"
                if cand.is_file():
                    found.append(cand)
                    if len(found) >= 2:
                        return found
        return found

    found = _collect_limited(root, max_depth=4, follow_root=False)
    if len(found) == 1:
        return found[0]
    if len(found) >= 2:
        return None
    repo_link = root / "repo"
    if repo_link.is_symlink() or repo_link.is_dir():
        repo_found = _collect_limited(repo_link, max_depth=5, follow_root=True)
        if len(repo_found) == 1:
            return repo_found[0]
    return None


def _env_has_db_prefix(root: Path) -> bool:
    env_text = safe_read_text(root / ".env")
    if not env_text:
        return False
    return bool(
        re.search(
            r"^\s*(?:export\s+)?[A-Z_]*(?:DB|TABLE)_PREFIX\s*=",
            env_text,
            re.MULTILINE,
        )
    )


def _has_repo_manifest(root: Path) -> bool:
    for name in REPO_MANIFEST_NAMES:
        if (root / name).is_file():
            return True
    try:
        for child in sorted(root.iterdir()):
            if child.name in PRUNED_DIRS or not child.is_dir() or child.is_symlink():
                continue
            for name in REPO_MANIFEST_NAMES:
                if (child / name).is_file():
                    return True
    except OSError:
        pass
    return False


def detect_profiles(scan: WorkspaceScan) -> list[str]:
    """Auto-detect applicable profiles from verified disk artifacts."""
    root = scan.root
    profiles = ["core"]

    wp_detected = False
    if (
        find_ddev_config(root) is not None
        or (root / "wp-config.php").is_file()
        or (root / "public_html" / "wp-config.php").is_file()
        or _env_has_db_prefix(root)
    ):
        wp_detected = True

    if not wp_detected:
        for cfg in scan.mcp_configs:
            txt = safe_read_text(cfg) or ""
            if ".ddev.site" in txt or "teducas-kb" in txt:
                wp_detected = True
                break

    if not wp_detected:
        for entry_rel in ("README.md", "AGENTS.md", "docs/README.md"):
            txt = safe_read_text(root / entry_rel)
            if txt and has_affirmative_teducas_kb_claim(txt):
                wp_detected = True
                break

    if wp_detected:
        profiles.append("wp-ddev")

    if _has_repo_manifest(root):
        profiles.append("repo")

    return profiles


def _is_vault_file(rel: str) -> bool:
    low = rel.lower()
    return "accesos" in low or Path(rel).name.startswith(".env")


def _is_env_placeholder(raw_val: str) -> bool:
    """Return True only when raw_val is strictly an env-var placeholder (never substring)."""
    val = raw_val.strip()
    if ENV_PLACEHOLDER_FULL_RE.fullmatch(val):
        return True
    parts = val.split(None, 1)
    if len(parts) == 2 and parts[0].lower() in ("basic", "bearer"):
        return bool(ENV_PLACEHOLDER_FULL_RE.fullmatch(parts[1].strip()))
    return False


def _looks_like_secret_value(raw_val: str) -> bool:
    """Distinguish real credential literals from prose words, filenames, mocks, and code types."""
    val = raw_val.strip().strip("`\"'*,;.)")
    if len(val) < 8:
        return False
    if _is_env_placeholder(val):
        return False
    low = val.lower()
    if low.startswith(("http://", "https://", "file://", "&", "*", "$", "{")):
        return False
    if any(tok in val for tok in ("(", ")", "->", "=>", "::")):
        return False
    if any(low.endswith(ext) for ext in NON_SECRET_EXTS):
        return False
    if ".env" in low:
        return False
    if any(p in low for p in ("placeholder", "example", "changeme", "your_", "xxxxxx")):
        return False
    if SYNTHETIC_MOCK_RE.fullmatch(val):
        return False
    if WP_APP_PASS_RE.fullmatch(val):
        return any(ch.isalpha() for ch in val) and any(ch.isdigit() for ch in val)
    if val.startswith(KNOWN_SECRET_PREFIXES):
        return True
    if val.isalpha() and len(val) < 24:
        return False
    has_letter = any(ch.isalpha() for ch in val)
    has_digit = any(ch.isdigit() for ch in val)
    has_special = any(ch in "!@#$%^&*+=~?" for ch in val)
    if has_letter and (has_digit or has_special):
        return True
    if len(val) >= 24 and re.fullmatch(r"[A-Za-z0-9+/=_-]+", val):
        return any(ch.isupper() for ch in val) and any(ch.islower() for ch in val)
    return False


def _line_has_md_secret(line: str) -> bool:
    for m in MD_BEARER_RE.finditer(line):
        if not _is_env_placeholder(m.group(1)):
            return True
    for rx in (MD_SECRET_KV_RE, MD_SECRET_TABLE_RE):
        for m in rx.finditer(line):
            if _looks_like_secret_value(m.group(1)):
                return True
    return False


def _find_mcp_json_secrets(data: object, prefix: str = "") -> list[str]:
    """Recursively locate secret-bearing string keys in parsed MCP JSON without returning values."""
    hits: list[str] = []
    if isinstance(data, dict):
        for k, v in data.items():
            key_str = str(k)
            path = f"{prefix}.{key_str}" if prefix else key_str
            if isinstance(v, str):
                s = v.strip()
                if not s or _is_env_placeholder(s):
                    continue
                m_auth = MCP_TOKEN_RE.search(s)
                if m_auth and len(m_auth.group(1)) >= 12 and not _is_env_placeholder(m_auth.group(1)):
                    hits.append(path)
                elif MCP_SECRET_KEY_RE.search(key_str) and _looks_like_secret_value(s):
                    hits.append(path)
            else:
                hits.extend(_find_mcp_json_secrets(v, path))
    elif isinstance(data, list):
        for idx, item in enumerate(data):
            hits.extend(_find_mcp_json_secrets(item, f"{prefix}[{idx}]"))
    return hits


def _extract_mcp_servers(cfg: Path, data: object) -> list[str]:
    if not isinstance(data, dict):
        return []
    if cfg.name == "opencode.json":
        section = data.get("mcp")
    else:
        section = data.get("mcpServers")
        if section is None:
            section = data.get("servers")
    if isinstance(section, dict):
        return sorted(str(k) for k in section.keys())
    return []


def _check_index_file(idx: Path, root: Path) -> list[CheckResult]:
    results: list[CheckResult] = []
    text = safe_read_text(idx)
    if text is None:
        return results
    rel = rel_str(idx, root)
    base = idx.parent

    seen_links: set[str] = set()
    seen_bt: set[str] = set()
    bad_links = 0
    checked = 0

    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if PENDING_LINE_RE.search(line):
            continue

        line_no_inline = INLINE_CODE_RE.sub(" ", line)
        for match in MD_LINK_RE.finditer(line_no_inline):
            raw_target = match.group(1).strip()
            if not raw_target:
                continue
            if raw_target.startswith(("http://", "https://", "mailto:", "#", "/", "~/")):
                continue
            if any(ch in raw_target for ch in ("<", ">", "{", "}", "*", "$")):
                continue
            target = raw_target.split("#", 1)[0].split("?", 1)[0]
            if not target or target in seen_links:
                continue
            seen_links.add(target)
            checked += 1
            if target.startswith("file://"):
                parsed_uri = urlparse(target)
                if parsed_uri.netloc in ("", "localhost"):
                    exists = Path(unquote(parsed_uri.path)).exists()
                else:
                    exists = False
            else:
                exists = (
                    (base / target).exists()
                    or (root / target).exists()
                    or (root / "repo" / target).exists()
                )
            if not exists:
                bad_links += 1
                results.append(
                    CheckResult(
                        id="index.links",
                        profile="core",
                        status="FAIL",
                        message=f"{rel} links missing file: {target}",
                        fix=f"Fix or remove link '{target}' in {rel}, or mark it as pending.",
                        evidence=[f"{rel} -> {target}"],
                    )
                )

        for match in BACKTICK_PATH_RE.finditer(line):
            target = match.group(1).strip()
            if not target or target in seen_bt or target in seen_links:
                continue
            if target.startswith(("/", "~", "http")):
                continue
            if any(ch in target for ch in ("<", ">", "{", "}", "*", "$")):
                continue
            seen_bt.add(target)
            checked += 1
            if not (
                (base / target).exists()
                or (root / target).exists()
                or (root / "repo" / target).exists()
            ):
                results.append(
                    CheckResult(
                        id="index.links",
                        profile="core",
                        status="WARN",
                        message=f"{rel} cites backticked path not found here: {target}",
                        fix=f"Verify '{target}' in {rel} or scope it clearly to its subdirectory.",
                        evidence=[f"{rel} -> {target}"],
                    )
                )

    if bad_links == 0:
        results.append(
            CheckResult(
                id="index.links",
                profile="core",
                status="PASS",
                message=f"{rel}: {checked} referenced paths checked, 0 broken links",
            )
        )
    return results


def check_core(scan: WorkspaceScan) -> list[CheckResult]:
    """Run universal AX checks applicable to every workspace/repo."""
    root = scan.root
    results: list[CheckResult] = []

    agents_path = root / "AGENTS.md"
    claude_path = root / "CLAUDE.md"
    agents_exists = agents_path.is_file()
    claude_is_link = claude_path.is_symlink()
    claude_is_file = claude_path.is_file() and not claude_is_link

    # 1. agents.exists
    if agents_exists:
        agents_text = safe_read_text(agents_path) or ""
        n_lines = len(agents_text.splitlines())
        n_bytes = agents_path.stat().st_size
        results.append(
            CheckResult(
                id="agents.exists",
                profile="core",
                status="PASS",
                message=f"AGENTS.md exists ({n_lines} lines, {n_bytes / 1024:.1f} KB)",
            )
        )
        # 2. agents.budget
        if n_lines > AGENTS_FAIL_LINES or n_bytes > AGENTS_FAIL_BYTES:
            results.append(
                CheckResult(
                    id="agents.budget",
                    profile="core",
                    status="FAIL",
                    message=(
                        f"AGENTS.md exceeds context budget ({n_lines} lines, "
                        f"{n_bytes / 1024:.1f} KB; hard cap {AGENTS_FAIL_LINES} lines / 32 KB)"
                    ),
                    fix="Move detailed prose into docs/ or references/ and keep AGENTS.md <=150 lines as a router.",
                    evidence=[f"AGENTS.md:{n_lines} lines/{n_bytes} bytes"],
                )
            )
        elif n_lines > AGENTS_WARN_LINES or n_bytes > AGENTS_WARN_BYTES:
            results.append(
                CheckResult(
                    id="agents.budget",
                    profile="core",
                    status="WARN",
                    message=(
                        f"AGENTS.md is growing large ({n_lines} lines, "
                        f"{n_bytes / 1024:.1f} KB; recommended <=150 lines / 16 KB)"
                    ),
                    fix="Trim AGENTS.md to <=150 lines by moving secondary details into docs/.",
                    evidence=[f"AGENTS.md:{n_lines} lines/{n_bytes} bytes"],
                )
            )
        else:
            results.append(
                CheckResult(
                    id="agents.budget",
                    profile="core",
                    status="PASS",
                    message=f"AGENTS.md within budget ({n_lines} lines, {n_bytes / 1024:.1f} KB)",
                )
            )

        # 3. claude.parity
        if agents_path.is_symlink() and claude_path.exists() and agents_path.resolve() == claude_path.resolve():
            results.append(
                CheckResult(
                    id="claude.parity",
                    profile="core",
                    status="PASS",
                    message="AGENTS.md -> CLAUDE.md symlink (shared single source)",
                )
            )
        elif claude_is_link:
            target = os.readlink(claude_path)
            if target == "AGENTS.md" and agents_exists:
                results.append(
                    CheckResult(
                        id="claude.parity",
                        profile="core",
                        status="PASS",
                        message="CLAUDE.md -> AGENTS.md symlink",
                    )
                )
            else:
                results.append(
                    CheckResult(
                        id="claude.parity",
                        profile="core",
                        status="WARN",
                        message=f"CLAUDE.md is a symlink to '{target}' instead of 'AGENTS.md'",
                        fix="Run `ln -sfn AGENTS.md CLAUDE.md` so all harnesses share one source.",
                        evidence=[f"CLAUDE.md -> {target}"],
                    )
                )
        elif claude_is_file:
            claude_text = safe_read_text(claude_path) or ""
            c_lines = len(claude_text.splitlines())
            imports_agents = "@AGENTS.md" in claude_text
            if imports_agents and c_lines <= CLAUDE_ADAPTER_MAX_LINES:
                results.append(
                    CheckResult(
                        id="claude.parity",
                        profile="core",
                        status="PASS",
                        message=f"CLAUDE.md is a lean @AGENTS.md adapter ({c_lines} lines)",
                    )
                )
            else:
                reason = (
                    f"{c_lines} lines exceeds {CLAUDE_ADAPTER_MAX_LINES}-line adapter cap"
                    if imports_agents
                    else "independent regular file without @AGENTS.md import (drift risk)"
                )
                results.append(
                    CheckResult(
                        id="claude.parity",
                        profile="core",
                        status="FAIL",
                        message=f"CLAUDE.md diverges from AGENTS.md: {reason}",
                        fix="Merge unique rules into AGENTS.md and replace CLAUDE.md with `ln -s AGENTS.md CLAUDE.md` or a <=25-line @AGENTS.md adapter.",
                        evidence=[f"CLAUDE.md:{c_lines} lines"],
                    )
                )
        else:
            results.append(
                CheckResult(
                    id="claude.parity",
                    profile="core",
                    status="WARN",
                    message="CLAUDE.md missing (Claude Code does not auto-load AGENTS.md without it)",
                    fix="Run `ln -s AGENTS.md CLAUDE.md` (or add a <=25-line adapter importing @AGENTS.md).",
                )
            )
    else:
        if claude_is_file:
            results.append(
                CheckResult(
                    id="agents.exists",
                    profile="core",
                    status="FAIL",
                    message="AGENTS.md missing (only CLAUDE.md exists; non-Claude harnesses will miss project rules)",
                    fix="Rename CLAUDE.md to AGENTS.md, trim to <=150 lines, and run `ln -s AGENTS.md CLAUDE.md`.",
                    evidence=["CLAUDE.md"],
                )
            )
        else:
            results.append(
                CheckResult(
                    id="agents.exists",
                    profile="core",
                    status="FAIL",
                    message="AGENTS.md missing at workspace root",
                    fix="Create a lean AGENTS.md router (<=150 lines) and symlink `ln -s AGENTS.md CLAUDE.md`.",
                )
            )

    # 4. index.links
    checked_any_idx = False
    for idx_rel in ("docs/README.md", "AGENTS.md"):
        idx_path = root / idx_rel
        if idx_path.is_file():
            checked_any_idx = True
            results.extend(_check_index_file(idx_path, root))
    if not checked_any_idx:
        results.append(
            CheckResult(
                id="index.links",
                profile="core",
                status="WARN",
                message="no AGENTS.md or docs/README.md index found to validate",
                fix="Add AGENTS.md with verified links to project docs.",
            )
        )

    # 5. mcp.declared
    if scan.mcp_configs:
        parsed_servers: dict[str, set[str]] = {}
        invalid_found = False
        for cfg in scan.mcp_configs:
            rel = rel_str(cfg, root)
            raw = safe_read_text(cfg)
            if raw is None:
                continue
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                invalid_found = True
                results.append(
                    CheckResult(
                        id="mcp.declared",
                        profile="core",
                        status="FAIL",
                        message=f"invalid JSON in {rel}: line {exc.lineno}",
                        fix=f"Fix JSON syntax error in {rel}.",
                        evidence=[f"{rel}:{exc.lineno}"],
                    )
                )
                continue
            parsed_servers[rel] = set(_extract_mcp_servers(cfg, data))

        if not invalid_found and len(parsed_servers) >= 2:
            items = list(parsed_servers.items())
            union = set().union(*parsed_servers.values())
            common = set.intersection(*parsed_servers.values())
            diff = sorted(union - common)
            if diff:
                summary_map = ", ".join(f"{k}={sorted(v)}" for k, v in items)
                results.append(
                    CheckResult(
                        id="mcp.declared",
                        profile="core",
                        status="WARN",
                        message=f"MCP config drift across harnesses (diff: {', '.join(diff)}; {summary_map})",
                        fix="Sync MCP server definitions across .mcp.json and opencode.json so harnesses see the same tools.",
                        evidence=diff,
                    )
                )
            else:
                results.append(
                    CheckResult(
                        id="mcp.declared",
                        profile="core",
                        status="PASS",
                        message=f"MCP configs valid and aligned ({', '.join(sorted(common)) or 'no servers'})",
                    )
                )
        elif not invalid_found and len(parsed_servers) == 1:
            rel, servers = next(iter(parsed_servers.items()))
            results.append(
                CheckResult(
                    id="mcp.declared",
                    profile="core",
                    status="PASS",
                    message=f"{rel} valid JSON ({', '.join(sorted(servers)) or 'no servers'})",
                )
            )

    # 6. secrets.scan (NEVER include matched secret value in output)
    secret_fails = 0
    for md in scan.md_files:
        text = safe_read_text(md)
        if text is None:
            continue
        rel = rel_str(md, root)
        vault = _is_vault_file(rel)
        vault_warned = False
        for lineno, line in enumerate(text.splitlines(), start=1):
            if _line_has_md_secret(line):
                if vault:
                    if not vault_warned:
                        vault_warned = True
                        results.append(
                            CheckResult(
                                id="secrets.scan",
                                profile="core",
                                status="WARN",
                                message=f"secret in out-of-git vault file {rel} (value hidden)",
                                fix=f"Confirm {rel} is listed in .gitignore and never committed.",
                                evidence=[rel],
                            )
                        )
                else:
                    secret_fails += 1
                    results.append(
                        CheckResult(
                            id="secrets.scan",
                            profile="core",
                            status="FAIL",
                            message=f"possible literal secret at {rel}:{lineno} (value hidden)",
                            fix=f"Replace literal value at {rel}:{lineno} with a reference to .env and rotate if ever committed.",
                            evidence=[f"{rel}:{lineno}"],
                        )
                    )

    for cfg in scan.mcp_configs:
        text = safe_read_text(cfg)
        if text is None:
            continue
        rel = rel_str(cfg, root)
        parsed_mcp: object | None = None
        try:
            parsed_mcp = json.loads(text)
        except json.JSONDecodeError:
            parsed_mcp = None

        if parsed_mcp is not None:
            for key_path in _find_mcp_json_secrets(parsed_mcp):
                secret_fails += 1
                results.append(
                    CheckResult(
                        id="secrets.scan",
                        profile="core",
                        status="FAIL",
                        message=f"literal secret in {rel} at {key_path} (value hidden)",
                        fix=f"Move literal secret at {rel} ({key_path}) into an environment variable (${{VAR}} or {{env:VAR}}).",
                        evidence=[f"{rel}:{key_path}"],
                    )
                )
        else:
            for lineno, line in enumerate(text.splitlines(), start=1):
                for match in MCP_TOKEN_RE.finditer(line):
                    token_val = match.group(1)
                    if len(token_val) >= 12 and not _is_env_placeholder(token_val):
                        secret_fails += 1
                        results.append(
                            CheckResult(
                                id="secrets.scan",
                                profile="core",
                                status="FAIL",
                                message=f"literal Basic/Bearer token at {rel}:{lineno} (value hidden)",
                                fix=f"Move literal token out of {rel}:{lineno} into an environment variable (${{VAR}} or {{env:VAR}}).",
                                evidence=[f"{rel}:{lineno}"],
                            )
                        )
                        break

    if secret_fails == 0:
        results.append(
            CheckResult(
                id="secrets.scan",
                profile="core",
                status="PASS",
                message="no literal secrets detected in versioned markdown or MCP configs",
            )
        )

    # 7. secrets.gitignore
    if (root / ".env").is_file():
        gi_text = safe_read_text(root / ".gitignore")
        if gi_text is None:
            results.append(
                CheckResult(
                    id="secrets.gitignore",
                    profile="core",
                    status="WARN",
                    message=".env present but .gitignore is missing",
                    fix="Create .gitignore and add `.env` so credentials are never committed.",
                )
            )
        elif re.search(
            r"^\s*(?:\*\*/)?/?(?:\*\.env|\.env(?:\.\*|\*)?)\s*(?:#.*)?$",
            gi_text,
            re.MULTILINE,
        ):
            results.append(
                CheckResult(
                    id="secrets.gitignore",
                    profile="core",
                    status="PASS",
                    message=".gitignore covers .env",
                )
            )
        else:
            results.append(
                CheckResult(
                    id="secrets.gitignore",
                    profile="core",
                    status="WARN",
                    message=".gitignore does not list .env",
                    fix="Add `.env` to .gitignore.",
                )
            )

    # 8. skills.hygiene
    skill_dirs: list[tuple[str, Path]] = []
    seen_real: set[Path] = set()
    for rel_dir in (".agents/skills", ".claude/skills"):
        d = root / rel_dir
        if d.is_symlink() and not d.exists():
            results.append(
                CheckResult(
                    id="skills.hygiene",
                    profile="core",
                    status="FAIL",
                    message=f"broken skills directory symlink: {rel_dir}",
                    fix=f"Fix or remove broken symlink {rel_dir}.",
                    evidence=[rel_dir],
                )
            )
            continue
        if d.is_dir():
            resolved = d.resolve()
            if resolved not in seen_real:
                seen_real.add(resolved)
                skill_dirs.append((rel_dir, d))

    if not skill_dirs and not any(r.id == "skills.hygiene" for r in results):
        results.append(
            CheckResult(
                id="skills.hygiene",
                profile="core",
                status="PASS",
                message="no local skills directory (inherits global skills cleanly)",
            )
        )
    elif skill_dirs:
        entry_count = 0
        skill_fails = 0
        for rel_dir, d in skill_dirs:
            try:
                entries = sorted(d.iterdir())
            except OSError:
                continue
            for entry in entries:
                entry_count += 1
                entry_rel = f"{rel_dir}/{entry.name}"
                if entry.is_symlink() and not entry.exists():
                    skill_fails += 1
                    results.append(
                        CheckResult(
                            id="skills.hygiene",
                            profile="core",
                            status="FAIL",
                            message=f"broken skill symlink: {entry_rel}",
                            fix=f"Repair or remove broken symlink {entry_rel}.",
                            evidence=[entry_rel],
                        )
                    )
                elif entry.is_dir():
                    skill_file = entry / "SKILL.md"
                    if skill_file.is_symlink() and not skill_file.exists():
                        skill_fails += 1
                        results.append(
                            CheckResult(
                                id="skills.hygiene",
                                profile="core",
                                status="FAIL",
                                message=f"broken SKILL.md symlink in {entry_rel}",
                                fix=f"Repair or replace broken symlink {entry_rel}/SKILL.md.",
                                evidence=[f"{entry_rel}/SKILL.md"],
                            )
                        )
                        continue
                    try:
                        names = set(os.listdir(entry))
                    except OSError:
                        continue
                    if "SKILL.md" not in names and "skill.md" in names:
                        skill_fails += 1
                        results.append(
                            CheckResult(
                                id="skills.hygiene",
                                profile="core",
                                status="FAIL",
                                message=f"non-standard lowercase skill.md in {entry_rel}",
                                fix=f"Rename {entry_rel}/skill.md to {entry_rel}/SKILL.md.",
                                evidence=[f"{entry_rel}/skill.md"],
                            )
                        )
                    elif "SKILL.md" not in names:
                        results.append(
                            CheckResult(
                                id="skills.hygiene",
                                profile="core",
                                status="WARN",
                                message=f"{entry_rel} has no SKILL.md",
                                fix=f"Add SKILL.md to {entry_rel} or remove the non-skill directory.",
                                evidence=[entry_rel],
                            )
                        )
        if skill_fails == 0:
            results.append(
                CheckResult(
                    id="skills.hygiene",
                    profile="core",
                    status="PASS",
                    message=f"{entry_count} local skill entries checked, 0 broken links or casing errors",
                )
            )
        if entry_count > 0 and agents_exists:
            agents_txt = safe_read_text(agents_path) or ""
            if "skill" not in agents_txt.lower():
                results.append(
                    CheckResult(
                        id="skills.hygiene",
                        profile="core",
                        status="WARN",
                        message="AGENTS.md does not mention available local skills",
                        fix="List local skills and how to invoke them in AGENTS.md.",
                    )
                )

    # 9. rules.hygiene (path-scoped rules across .agents/rules, .claude/rules, .cursor/rules)
    results.extend(_check_rules_hygiene(root))

    # 10. hooks.hygiene (.claude/settings.json, .gemini/config/hooks.json)
    results.extend(_check_hooks_hygiene(root))

    return results


def _check_rules_hygiene(root: Path) -> list[CheckResult]:
    """Validate path-scoped rules directories for multi-harness portability pitfalls."""
    existing_dirs = [(rel, root / rel) for rel in RULES_DIR_NAMES if (root / rel).is_dir()]
    if not existing_dirs:
        return []

    results: list[CheckResult] = []
    canonical_stems: set[str] = set()
    agents_rules_dir = root / ".agents" / "rules"
    if agents_rules_dir.is_dir():
        try:
            for item in agents_rules_dir.iterdir():
                if item.is_file() or item.is_symlink():
                    canonical_stems.add(item.stem)
        except OSError:
            pass

    total_entries = 0
    rule_fails = 0
    for rel_dir, d in existing_dirs:
        try:
            entries = sorted(d.iterdir())
        except OSError:
            continue
        for entry in entries:
            if entry.is_dir() and not entry.is_symlink():
                continue
            total_entries += 1
            entry_rel = f"{rel_dir}/{entry.name}"
            if entry.is_symlink() and not entry.exists():
                rule_fails += 1
                results.append(
                    CheckResult(
                        id="rules.hygiene",
                        profile="core",
                        status="FAIL",
                        message=f"broken rule symlink: {entry_rel}",
                        fix=f"Fix or remove broken symlink {entry_rel}.",
                        evidence=[entry_rel],
                    )
                )
                continue

            if rel_dir == ".claude/rules":
                if entry.suffix == ".mdc":
                    rule_fails += 1
                    results.append(
                        CheckResult(
                            id="rules.hygiene",
                            profile="core",
                            status="FAIL",
                            message=f"Claude Code skips .mdc rule files: {entry_rel}",
                            fix=f"Replace {entry_rel} with a .md symlink targeting ../../.agents/rules/{entry.stem}.md.",
                            evidence=[entry_rel],
                        )
                    )
                    continue
                if entry.suffix == ".md":
                    txt = safe_read_text(entry) or ""
                    fm = FRONTMATTER_RE.match(txt)
                    if not fm or not YAML_PATHS_KEY_RE.search(fm.group(1)):
                        results.append(
                            CheckResult(
                                id="rules.hygiene",
                                profile="core",
                                status="WARN",
                                message=f"{entry_rel} lacks YAML 'paths:' frontmatter (loads always-on as context bloat)",
                                fix=f"Add a 'paths:' list in {entry_rel} frontmatter to scope it on demand.",
                                evidence=[entry_rel],
                            )
                        )
                if not entry.is_symlink() and entry.stem in canonical_stems:
                    results.append(
                        CheckResult(
                            id="rules.hygiene",
                            profile="core",
                            status="WARN",
                            message=f"{entry_rel} is a regular copy duplicating .agents/rules/{entry.stem}.md",
                            fix=f"Replace {entry_rel} with relative symlink `ln -sfn ../../.agents/rules/{entry.stem}.md {entry_rel}`.",
                            evidence=[entry_rel],
                        )
                    )

            elif rel_dir == ".cursor/rules":
                if entry.suffix == ".md":
                    rule_fails += 1
                    results.append(
                        CheckResult(
                            id="rules.hygiene",
                            profile="core",
                            status="FAIL",
                            message=f"Cursor ignores plain .md files under .cursor/rules/: {entry_rel}",
                            fix=f"Rename or symlink {entry_rel} as .cursor/rules/{entry.stem}.mdc.",
                            evidence=[entry_rel],
                        )
                    )
                    continue
                if entry.suffix == ".mdc":
                    txt = safe_read_text(entry) or ""
                    fm = FRONTMATTER_RE.match(txt)
                    if fm and YAML_LIST_GLOBS_RE.search(fm.group(1)):
                        rule_fails += 1
                        results.append(
                            CheckResult(
                                id="rules.hygiene",
                                profile="core",
                                status="FAIL",
                                message=f"{entry_rel} defines 'globs:' as a YAML list (Cursor requires a comma-separated string)",
                                fix=f"Change 'globs:' in {entry_rel} to a single comma-separated string (e.g. globs: \"**/*.ts,**/*.tsx\").",
                                evidence=[entry_rel],
                            )
                        )
                if not entry.is_symlink() and entry.stem in canonical_stems:
                    results.append(
                        CheckResult(
                            id="rules.hygiene",
                            profile="core",
                            status="WARN",
                            message=f"{entry_rel} is a regular copy duplicating .agents/rules/{entry.stem}.md",
                            fix=f"Replace {entry_rel} with relative symlink `ln -sfn ../../.agents/rules/{entry.stem}.md {entry_rel}`.",
                            evidence=[entry_rel],
                        )
                    )

    if rule_fails == 0:
        results.append(
            CheckResult(
                id="rules.hygiene",
                profile="core",
                status="PASS",
                message=f"{total_entries} path-scoped rule file(s) checked, 0 broken links or format errors",
            )
        )
    return results


def _extract_hook_commands(data: object) -> list[str]:
    cmds: list[str] = []
    if isinstance(data, dict):
        if isinstance(data.get("command"), str):
            cmds.append(data["command"])
        for v in data.values():
            cmds.extend(_extract_hook_commands(v))
    elif isinstance(data, list):
        for item in data:
            cmds.extend(_extract_hook_commands(item))
    return cmds


def _check_hooks_hygiene(root: Path) -> list[CheckResult]:
    """Validate harness hook config JSON, secret hygiene, and local hook script paths."""
    existing = [(rel, root / rel) for rel in HOOKS_CONFIG_NAMES if (root / rel).is_file()]
    if not existing:
        return []

    results: list[CheckResult] = []
    hook_fails = 0
    checked_scripts = 0

    for rel, cfg in existing:
        raw = safe_read_text(cfg)
        if raw is None:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            hook_fails += 1
            results.append(
                CheckResult(
                    id="hooks.hygiene",
                    profile="core",
                    status="FAIL",
                    message=f"invalid JSON in {rel}: line {exc.lineno}",
                    fix=f"Fix JSON syntax error in {rel}.",
                    evidence=[f"{rel}:{exc.lineno}"],
                )
            )
            continue

        for key_path in _find_mcp_json_secrets(data):
            hook_fails += 1
            results.append(
                CheckResult(
                    id="hooks.hygiene",
                    profile="core",
                    status="FAIL",
                    message=f"literal secret in {rel} at {key_path} (value hidden)",
                    fix=f"Move literal secret out of {rel} ({key_path}) into an environment variable.",
                    evidence=[f"{rel}:{key_path}"],
                )
            )

        hooks_section = data.get("hooks") if isinstance(data, dict) else None
        if hooks_section is not None:
            for cmd in _extract_hook_commands(hooks_section):
                normalized = re.sub(
                    r"\$\{?CLAUDE_PROJECT_DIR\}?/", "", cmd
                )
                for m in HOOK_SCRIPT_RE.finditer(normalized):
                    rel_script = m.group(1)
                    if _is_placeholder_token(rel_script):
                        continue
                    checked_scripts += 1
                    if not (root / rel_script).exists():
                        hook_fails += 1
                        results.append(
                            CheckResult(
                                id="hooks.hygiene",
                                profile="core",
                                status="FAIL",
                                message=f"hook script '{rel_script}' referenced in {rel} does not exist",
                                fix=f"Create '{rel_script}' or fix the hook command path in {rel}.",
                                evidence=[f"{rel} -> {rel_script}"],
                            )
                        )

    if hook_fails == 0:
        results.append(
            CheckResult(
                id="hooks.hygiene",
                profile="core",
                status="PASS",
                message=f"{len(existing)} hook config(s) valid JSON, {checked_scripts} hook script(s) verified, 0 literal secrets",
            )
        )
    return results


def check_wp_ddev(scan: WorkspaceScan, active_profiles: list[str]) -> list[CheckResult]:
    """WordPress + DDEV + TEDUCAS profile checks (with hybrid monorepo support)."""
    root = scan.root
    results: list[CheckResult] = []
    is_hybrid = (
        ("repo" in active_profiles)
        and not (root / ".ddev" / "config.yaml").is_file()
        and not (root / "wp-config.php").is_file()
        and not (root / "public_html" / "wp-config.php").is_file()
    )

    # 1. wp.ddev_urls
    ddev_cfg = find_ddev_config(root)
    ddev_name = ""
    if ddev_cfg is not None:
        cfg_text = safe_read_text(ddev_cfg) or ""
        m = DDEV_NAME_RE.search(cfg_text)
        if m:
            ddev_name = m.group(1).strip()

    if not ddev_name:
        if not is_hybrid:
            results.append(
                CheckResult(
                    id="wp.ddev_urls",
                    profile="wp-ddev",
                    status="WARN",
                    message="no .ddev/config.yaml name found",
                    fix="Verify .ddev/config.yaml exists or run with --profile core if this is not a DDEV workspace.",
                )
            )
    elif not scan.mcp_configs:
        if not is_hybrid:
            results.append(
                CheckResult(
                    id="wp.ddev_urls",
                    profile="wp-ddev",
                    status="WARN",
                    message=f"DDEV name '{ddev_name}' but no MCP config to compare",
                    fix="Configure .mcp.json / opencode.json if this workspace uses local site MCPs.",
                )
            )
        else:
            results.append(
                CheckResult(
                    id="wp.ddev_urls",
                    profile="wp-ddev",
                    status="PASS",
                    message=f"DDEV '{ddev_name}' found in hybrid monorepo (no conflicting MCP URLs)",
                )
            )
    else:
        bad_urls = 0
        seen_urls = 0
        for cfg in scan.mcp_configs:
            txt = safe_read_text(cfg) or ""
            rel = rel_str(cfg, root)
            for host in sorted(set(DDEV_URL_RE.findall(txt))):
                seen_urls += 1
                if host != ddev_name:
                    bad_urls += 1
                    results.append(
                        CheckResult(
                            id="wp.ddev_urls",
                            profile="wp-ddev",
                            status="FAIL",
                            message=(
                                f"{rel} points to '{host}.ddev.site' "
                                f"but .ddev/config.yaml name is '{ddev_name}'"
                            ),
                            fix=f"Update {rel} URL to 'https://{ddev_name}.ddev.site' (or verify .ddev/config.yaml).",
                            evidence=[f"{rel}:{host}.ddev.site", f"ddev:{ddev_name}"],
                        )
                    )
        if bad_urls == 0:
            if seen_urls > 0:
                results.append(
                    CheckResult(
                        id="wp.ddev_urls",
                        profile="wp-ddev",
                        status="PASS",
                        message=f"MCP config URLs match DDEV name '{ddev_name}'",
                    )
                )
            elif is_hybrid:
                results.append(
                    CheckResult(
                        id="wp.ddev_urls",
                        profile="wp-ddev",
                        status="PASS",
                        message=f"no local DDEV URL in MCP configs to conflict with '{ddev_name}'",
                    )
                )
            else:
                results.append(
                    CheckResult(
                        id="wp.ddev_urls",
                        profile="wp-ddev",
                        status="WARN",
                        message=f"no *.ddev.site URL in MCP configs to compare with '{ddev_name}'",
                        fix=f"Add local site URL 'https://{ddev_name}.ddev.site' to MCP configs if EMCP local is used.",
                    )
                )

    if ddev_name and scan.md_files:
        stale_hosts: set[str] = set()
        for md in scan.md_files:
            txt = safe_read_text(md) or ""
            for host in DDEV_HOST_RE.findall(txt):
                if host != ddev_name:
                    stale_hosts.add(host)
        for host in sorted(stale_hosts):
            results.append(
                CheckResult(
                    id="wp.ddev_urls",
                    profile="wp-ddev",
                    status="WARN",
                    message=(
                        f"a markdown doc mentions '{host}.ddev.site' "
                        f"(DDEV name here is '{ddev_name}')"
                    ),
                    fix=f"Fix stale '{host}.ddev.site' references in docs or mark them historical.",
                    evidence=[f"{host}.ddev.site"],
                )
            )

    # 2. wp.db_prefix
    env_text = safe_read_text(root / ".env")
    env_prefix = ""
    if env_text:
        m = ENV_DB_PREFIX_RE.search(env_text)
        if m:
            env_prefix = m.group(1).strip()

    if not env_prefix:
        if not is_hybrid:
            results.append(
                CheckResult(
                    id="wp.db_prefix",
                    profile="wp-ddev",
                    status="WARN",
                    message="no DB prefix key (*DB_PREFIX/*TABLE_PREFIX) in .env",
                    fix="Set DB_PREFIX in .env as the single source of truth for table prefixes.",
                )
            )
    elif not scan.md_files:
        results.append(
            CheckResult(
                id="wp.db_prefix",
                profile="wp-ddev",
                status="WARN",
                message="no markdown docs to compare with DB prefix",
                fix="Document the single-source facts table referencing .env DB_PREFIX.",
            )
        )
    else:
        np = env_prefix.rstrip("_")
        keep_hits: list[str] = []
        drift_hits: list[str] = []
        for md in scan.md_files:
            txt = safe_read_text(md) or ""
            rel = rel_str(md, root)
            is_vault = _is_vault_file(rel) or "secret" in rel.lower()
            for lineno, line in enumerate(txt.splitlines(), start=1):
                if not DB_PREFIX_CONTEXT_RE.search(line):
                    continue
                if PROD_CONTEXT_RE.search(line) or PREFIX_NEGATION_RE.search(line):
                    continue
                tokens = PREFIX_TOKEN_RE.findall(line)
                if not tokens:
                    continue
                if any(tk.rstrip("_") == np for tk in tokens):
                    continue
                loc = f"{rel}:{lineno}"
                if is_vault:
                    keep_hits.append(loc)
                else:
                    drift_hits.append(loc)

        for loc in keep_hits:
            results.append(
                CheckResult(
                    id="wp.db_prefix",
                    profile="wp-ddev",
                    status="WARN",
                    message=f"{loc} holds a different prefix (out-of-git vault, likely prod)",
                    fix="Confirm this vault entry documents production and stays out of git.",
                    evidence=[loc],
                )
            )

        distinct_drift_files = sorted({h.split(":", 1)[0] for h in drift_hits})
        if not drift_hits and not keep_hits:
            results.append(
                CheckResult(
                    id="wp.db_prefix",
                    profile="wp-ddev",
                    status="PASS",
                    message=f"docs consistent with .env DB prefix '{env_prefix}'",
                )
            )
        elif len(distinct_drift_files) == 1:
            results.append(
                CheckResult(
                    id="wp.db_prefix",
                    profile="wp-ddev",
                    status="WARN",
                    message=f"{drift_hits[0]} states a prefix different from .env ('{env_prefix}')",
                    fix=f"Verify {drift_hits[0]}: align with .env '{env_prefix}' or label explicitly as production.",
                    evidence=drift_hits,
                )
            )
        elif len(distinct_drift_files) >= 2:
            for loc in drift_hits:
                results.append(
                    CheckResult(
                        id="wp.db_prefix",
                        profile="wp-ddev",
                        status="FAIL",
                        message=f"{loc} states a prefix different from .env ('{env_prefix}')",
                        fix=f"Update {loc} to match .env '{env_prefix}' or link to the single-source facts table.",
                        evidence=[loc],
                    )
                )

    # 3. wp.env_empty
    if env_text:
        for key in ("WP_URL", "SSH_HOST"):
            if re.search(
                rf"""^\s*{key}=\s*(?:""|'')?\s*(?:#.*)?$""",
                env_text,
                re.MULTILINE,
            ):
                results.append(
                    CheckResult(
                        id="wp.env_empty",
                        profile="wp-ddev",
                        status="WARN",
                        message=f"{key} is empty in .env",
                        fix=f"Fill {key} in .env or mark it as 'desconocido' in the facts table.",
                        evidence=[f".env:{key}"],
                    )
                )

    # 4. wp.teducas_kb
    kb_claimed_in: list[str] = []
    for md in scan.md_files:
        txt = safe_read_text(md) or ""
        if has_affirmative_teducas_kb_claim(txt):
            kb_claimed_in.append(rel_str(md, root))

    if kb_claimed_in:
        configured = any(
            "teducas-kb" in (safe_read_text(cfg) or "") for cfg in scan.mcp_configs
        )
        if configured:
            results.append(
                CheckResult(
                    id="wp.teducas_kb",
                    profile="wp-ddev",
                    status="PASS",
                    message="teducas-kb declared and configured",
                )
            )
        else:
            results.append(
                CheckResult(
                    id="wp.teducas_kb",
                    profile="wp-ddev",
                    status="FAIL",
                    message=(
                        f"teducas-kb claimed in {', '.join(kb_claimed_in[:3])} "
                        "but absent from MCP configs"
                    ),
                    fix="Remove teducas-kb claims from client docs (teducas-kb lives at root only) or configure it if this is the root workspace.",
                    evidence=kb_claimed_in[:5],
                )
            )
    else:
        results.append(
            CheckResult(
                id="wp.teducas_kb",
                profile="wp-ddev",
                status="PASS",
                message="teducas-kb not claimed in docs",
            )
        )

    return results


def _extract_code_snippets(markdown: str) -> str:
    parts: list[str] = []
    for m in FENCED_CODE_RE.finditer(markdown):
        clean_lines = [
            ln for ln in m.group(1).splitlines() if not ln.lstrip().startswith("#")
        ]
        parts.append("\n".join(clean_lines))
    stripped = FENCED_CODE_RE.sub(" ", markdown)
    for m in INLINE_CODE_RE.finditer(stripped):
        parts.append(m.group(1))
    return "\n".join(parts)


def _collect_pkg_scripts(root: Path) -> tuple[bool, set[str]]:
    """Collect package.json scripts from root and up to depth-2 subpackages (monorepos)."""
    has_any = False
    scripts: set[str] = set()
    candidates: list[Path] = []
    if (root / "package.json").is_file():
        candidates.append(root / "package.json")
    base_depth = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        cur = Path(dirpath)
        depth = len(cur.parts) - base_depth
        if depth >= 2:
            dirnames[:] = []
        else:
            dirnames[:] = sorted(d for d in dirnames if d not in PRUNED_DIRS)
        if depth > 0 and "package.json" in filenames:
            candidates.append(cur / "package.json")

    for pkg_path in candidates:
        raw_pkg = safe_read_text(pkg_path)
        if not raw_pkg:
            continue
        try:
            parsed = json.loads(raw_pkg)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            has_any = True
            if isinstance(parsed.get("scripts"), dict):
                scripts.update(str(k) for k in parsed["scripts"].keys())
    return has_any, scripts


def _is_placeholder_token(tok: str) -> bool:
    return (
        not tok
        or tok.startswith("-")
        or any(ch in tok for ch in ("<", ">", "{", "}", "*", "$", "="))
    )


def check_repo(scan: WorkspaceScan) -> list[CheckResult]:
    """Software repository / monorepo profile checks."""
    root = scan.root
    results: list[CheckResult] = []
    agents_text = safe_read_text(root / "AGENTS.md") or ""

    has_pkg_json, pkg_scripts = _collect_pkg_scripts(root)

    make_targets: set[str] | None = None
    makefile_path = root / "Makefile"
    if makefile_path.is_file():
        mk_text = safe_read_text(makefile_path) or ""
        make_targets = set(MAKEFILE_DEF_RE.findall(mk_text))

    # 1. repo.commands
    snippets = _extract_code_snippets(agents_text) if agents_text else ""
    if agents_text:
        missing_cmds: list[tuple[str, str]] = []
        checked_cmds = 0

        if has_pkg_json:
            referenced_scripts: set[str] = set()
            for m in PKG_RUN_RE.finditer(snippets):
                tok = m.group(1)
                if not _is_placeholder_token(tok):
                    referenced_scripts.add(tok)
            for m in PKG_DIRECT_RE.finditer(snippets):
                tok = m.group(1)
                if not _is_placeholder_token(tok) and tok not in PKG_BUILTINS:
                    referenced_scripts.add(tok)
            for sc in sorted(referenced_scripts):
                checked_cmds += 1
                if sc not in pkg_scripts:
                    missing_cmds.append(
                        (
                            f"package.json script '{sc}' referenced in AGENTS.md does not exist",
                            f"Add '{sc}' to package.json scripts or fix the command in AGENTS.md.",
                        )
                    )

        if make_targets is not None:
            referenced_targets: set[str] = set()
            for m in MAKE_TARGET_RE.finditer(snippets):
                tok = m.group(1)
                if not _is_placeholder_token(tok):
                    referenced_targets.add(tok)
            for tgt in sorted(referenced_targets):
                checked_cmds += 1
                if tgt not in make_targets:
                    missing_cmds.append(
                        (
                            f"Makefile target '{tgt}' referenced in AGENTS.md does not exist",
                            f"Add target '{tgt}' to Makefile or fix the command in AGENTS.md.",
                        )
                    )

        referenced_local_scripts: set[str] = set()
        for m in LOCAL_SCRIPT_RE.finditer(snippets):
            rel_sc = m.group(1)
            if not _is_placeholder_token(rel_sc):
                referenced_local_scripts.add(rel_sc)
        for rel_sc in sorted(referenced_local_scripts):
            checked_cmds += 1
            if not (root / rel_sc).exists():
                missing_cmds.append(
                    (
                        f"local script '{rel_sc}' referenced in AGENTS.md does not exist",
                        f"Create '{rel_sc}' or remove/update the dead command in AGENTS.md.",
                    )
                )

        if missing_cmds:
            for msg, fix in missing_cmds:
                results.append(
                    CheckResult(
                        id="repo.commands",
                        profile="repo",
                        status="FAIL",
                        message=msg,
                        fix=fix,
                    )
                )
        else:
            results.append(
                CheckResult(
                    id="repo.commands",
                    profile="repo",
                    status="PASS",
                    message=f"{checked_cmds} referenced manifest/script commands verified",
                )
            )

    # 2. repo.backpressure
    has_verification_manifest = (
        bool(pkg_scripts & {"test", "lint", "typecheck", "check", "build", "verify"})
        or (root / "pyproject.toml").is_file()
        or (root / "Cargo.toml").is_file()
        or (root / "go.mod").is_file()
        or makefile_path.is_file()
    )
    if agents_text and has_verification_manifest:
        if BACKPRESSURE_RE.search(snippets):
            results.append(
                CheckResult(
                    id="repo.backpressure",
                    profile="repo",
                    status="PASS",
                    message="AGENTS.md declares deterministic verification/backpressure commands",
                )
            )
        else:
            results.append(
                CheckResult(
                    id="repo.backpressure",
                    profile="repo",
                    status="WARN",
                    message="AGENTS.md does not declare any test/lint/typecheck/build verification command",
                    fix="Document the exact fast test, lint, or typecheck command in AGENTS.md so agents self-verify.",
                )
            )

    # 3. repo.env_example
    if (root / ".env").is_file():
        has_tpl = any(
            (root / name).is_file()
            for name in (".env.example", ".env.sample", ".env.template")
        )
        if has_tpl:
            results.append(
                CheckResult(
                    id="repo.env_example",
                    profile="repo",
                    status="PASS",
                    message=".env template (.env.example/.env.sample/.env.template) present",
                )
            )
        else:
            results.append(
                CheckResult(
                    id="repo.env_example",
                    profile="repo",
                    status="WARN",
                    message=".env present without .env.example template",
                    fix="Add a committed .env.example with empty/placeholder keys so agents know required env vars.",
                )
            )

    # 4. repo.monorepo_hint
    subpackages: list[Path] = []
    seen_subs: set[Path] = set()
    for parent_name in ("packages", "apps"):
        parent = root / parent_name
        if parent.is_dir():
            try:
                for child in sorted(parent.iterdir()):
                    if not child.is_dir() or child.name.startswith("."):
                        continue
                    has_sub_manifest = any(
                        (child / m).is_file() for m in REPO_MANIFEST_NAMES
                    ) or (child / ".ddev" / "config.yaml").is_file()
                    if has_sub_manifest and child.resolve() not in seen_subs:
                        seen_subs.add(child.resolve())
                        subpackages.append(child)
            except OSError:
                pass

    root_pkg_raw = safe_read_text(root / "package.json")
    if root_pkg_raw:
        try:
            root_pkg = json.loads(root_pkg_raw)
            ws_cfg = root_pkg.get("workspaces") if isinstance(root_pkg, dict) else None
            ws_patterns: list[str] = []
            if isinstance(ws_cfg, list):
                ws_patterns = [str(x) for x in ws_cfg if isinstance(x, str)]
            elif isinstance(ws_cfg, dict) and isinstance(ws_cfg.get("packages"), list):
                ws_patterns = [str(x) for x in ws_cfg["packages"] if isinstance(x, str)]
            for pat in ws_patterns:
                if pat.startswith("!"):
                    continue
                for match in sorted(root.glob(pat)):
                    if not match.is_dir() or match.name.startswith("."):
                        continue
                    if any(part in PRUNED_DIRS for part in match.relative_to(root).parts):
                        continue
                    res = match.resolve()
                    if res not in seen_subs and any(
                        (match / m).is_file() for m in REPO_MANIFEST_NAMES
                    ):
                        seen_subs.add(res)
                        subpackages.append(match)
        except (json.JSONDecodeError, ValueError, OSError):
            pass

    if subpackages:
        unindexed: list[str] = []
        for sub in subpackages:
            rel_sub = rel_str(sub, root)
            if (sub / "AGENTS.md").is_file() or rel_sub in agents_text:
                continue
            unindexed.append(rel_sub)
        if unindexed:
            results.append(
                CheckResult(
                    id="repo.monorepo_hint",
                    profile="repo",
                    status="WARN",
                    message=f"monorepo packages not indexed in AGENTS.md and without nested AGENTS.md: {', '.join(unindexed[:5])}",
                    fix="Index subpackages in root AGENTS.md or add a lean nested AGENTS.md per active package.",
                    evidence=unindexed[:5],
                )
            )
        else:
            results.append(
                CheckResult(
                    id="repo.monorepo_hint",
                    profile="repo",
                    status="PASS",
                    message=f"{len(subpackages)} monorepo subpackage(s) indexed or have nested AGENTS.md",
                )
            )

    # 5. repo.static_gates (tsconfig strictness + pre-commit/CI gates)
    tsconfig_path = root / "tsconfig.json"
    if tsconfig_path.is_file():
        ts_raw = safe_read_text(tsconfig_path) or ""
        ts_clean = JSONC_BLOCK_COMMENT_RE.sub("", JSONC_LINE_COMMENT_RE.sub("", ts_raw))
        strict_enabled: bool | None = None
        try:
            ts_data = json.loads(ts_clean)
            if isinstance(ts_data, dict):
                co = ts_data.get("compilerOptions")
                if isinstance(co, dict) and "strict" in co:
                    strict_enabled = bool(co.get("strict"))
                else:
                    strict_enabled = False
        except json.JSONDecodeError:
            if re.search(r'"strict"\s*:\s*true', ts_clean):
                strict_enabled = True
            else:
                strict_enabled = False

        if strict_enabled:
            results.append(
                CheckResult(
                    id="repo.static_gates",
                    profile="repo",
                    status="PASS",
                    message="tsconfig.json enables compilerOptions.strict",
                )
            )
        else:
            results.append(
                CheckResult(
                    id="repo.static_gates",
                    profile="repo",
                    status="WARN",
                    message="tsconfig.json does not enable compilerOptions.strict",
                    fix='Enable "strict": true in tsconfig.json compilerOptions so agents catch type/null bugs deterministically.',
                    evidence=["tsconfig.json"],
                )
            )

    ci_gates: list[str] = []
    if (root / ".pre-commit-config.yaml").is_file():
        ci_gates.append(".pre-commit-config.yaml")
    if (root / ".husky").is_dir():
        ci_gates.append(".husky/")
    if (root / "lefthook.yml").is_file() or (root / ".lefthook.yml").is_file():
        ci_gates.append("lefthook.yml")
    if (root / ".gitlab-ci.yml").is_file():
        ci_gates.append(".gitlab-ci.yml")
    wf_dir = root / ".github" / "workflows"
    if wf_dir.is_dir():
        try:
            if any(p.suffix in (".yml", ".yaml") for p in wf_dir.iterdir() if p.is_file()):
                ci_gates.append(".github/workflows/")
        except OSError:
            pass
    if ci_gates:
        results.append(
            CheckResult(
                id="repo.static_gates",
                profile="repo",
                status="PASS",
                message=f"automated CI/pre-commit gates present ({', '.join(ci_gates)})",
            )
        )

    # 6. repo.repro_env (lockfile + pinned runtime/container)
    found_locks = [lf for lf in LOCKFILE_NAMES if (root / lf).is_file()]
    found_pins = [pf for pf in RUNTIME_PIN_FILES if (root / pf).is_file()]
    has_pkg_deps = False
    if root_pkg_raw:
        try:
            rp = json.loads(root_pkg_raw)
            if isinstance(rp, dict):
                if isinstance(rp.get("engines"), dict) and rp["engines"]:
                    found_pins.append("package.json:engines")
                if bool(rp.get("dependencies")) or bool(rp.get("devDependencies")):
                    has_pkg_deps = True
        except json.JSONDecodeError:
            pass
    pyproject_raw = safe_read_text(root / "pyproject.toml")
    if pyproject_raw and re.search(r"(?m)^\s*requires-python\s*=", pyproject_raw):
        found_pins.append("pyproject.toml:requires-python")

    if found_locks or found_pins:
        parts: list[str] = []
        if found_locks:
            parts.append(f"lockfile={found_locks[0]}")
        if found_pins:
            parts.append(f"runtime={found_pins[0]}")
        results.append(
            CheckResult(
                id="repo.repro_env",
                profile="repo",
                status="PASS",
                message=f"reproducible environment signals present ({', '.join(parts)})",
            )
        )
    elif has_pkg_deps:
        results.append(
            CheckResult(
                id="repo.repro_env",
                profile="repo",
                status="WARN",
                message="package.json declares dependencies without a committed lockfile",
                fix="Commit a lockfile (pnpm-lock.yaml, package-lock.json, bun.lock, or yarn.lock) for reproducible agent installs.",
                evidence=["package.json"],
            )
        )

    return results


def compute_readiness(checks: list[CheckResult], active_profiles: list[str]) -> dict[str, str]:
    """Derive grounded L0-L4 AX maturity level from deterministic check results (no vanity score)."""
    fail_ids = {c.id for c in checks if c.status == "FAIL"}
    pass_ids = {c.id for c in checks if c.status == "PASS"}
    warn_count = sum(1 for c in checks if c.status == "WARN")
    fail_count = sum(1 for c in checks if c.status == "FAIL")

    if "agents.exists" in fail_ids or "secrets.scan" in fail_ids:
        return {
            "level": "L0",
            "label": "Unprepared",
            "next": "Create a lean AGENTS.md router and remove literal secrets to reach L1/L2.",
        }
    if fail_count > 0:
        return {
            "level": "L1",
            "label": "Foundational",
            "next": "Resolve all FAIL findings to reach L2 (Documented).",
        }

    has_parity = "claude.parity" in pass_ids
    has_backpressure = (
        "repo.backpressure" in pass_ids
        or ("wp-ddev" in active_profiles and "wp.ddev_urls" in pass_ids)
    )
    has_repro_or_static = (
        "repo.repro_env" in pass_ids
        or "repo.static_gates" in pass_ids
        or ("wp-ddev" in active_profiles and "wp.ddev_urls" in pass_ids)
    )
    if not (has_parity and has_backpressure and has_repro_or_static):
        return {
            "level": "L2",
            "label": "Documented",
            "next": "Add CLAUDE.md parity, verification commands, and reproducible env/static gates to reach L3 (optional for small single-session repos).",
        }

    has_guardrails = (
        "rules.hygiene" in pass_ids
        or "hooks.hygiene" in pass_ids
        or any(
            c.id == "repo.static_gates" and c.status == "PASS" and "CI/pre-commit" in c.message
            for c in checks
        )
    )
    if warn_count == 0 and has_guardrails:
        return {
            "level": "L4",
            "label": "Guarded",
            "next": "Keep audit.py --strict in CI and periodically prune rules/scaffolding that are no longer load-bearing.",
        }
    return {
        "level": "L3",
        "label": "Standardized",
        "next": "Clear remaining WARNs and add CI/pre-commit gates, path-scoped rules, or hooks to reach L4 (only when repo complexity justifies it).",
    }


def run_audit(root: Path, profile: str = "auto") -> dict:
    """Execute read-only AX audit on root and return structured report dict."""
    resolved = root.resolve()
    scan = scan_workspace(resolved)

    if profile == "auto":
        active = detect_profiles(scan)
    elif profile == "core":
        active = ["core"]
    elif profile == "wp-ddev":
        active = ["core", "wp-ddev"]
    elif profile == "repo":
        active = ["core", "repo"]
    elif profile == "all":
        active = ["core", "wp-ddev", "repo"]
    else:
        raise ValueError(f"Unknown profile: {profile}")

    checks: list[CheckResult] = []
    checks.extend(check_core(scan))
    if "wp-ddev" in active:
        checks.extend(check_wp_ddev(scan, active))
    if "repo" in active:
        checks.extend(check_repo(scan))

    summary = {
        "pass": sum(1 for c in checks if c.status == "PASS"),
        "warn": sum(1 for c in checks if c.status == "WARN"),
        "fail": sum(1 for c in checks if c.status == "FAIL"),
    }
    readiness = compute_readiness(checks, active)

    return {
        "workspace": str(resolved),
        "profiles_active": active,
        "readiness": readiness,
        "summary": summary,
        "checks": [asdict(c) for c in checks],
    }


def format_text(report: dict) -> str:
    """Render report dict as human- and agent-readable text with remediation hints."""
    r = report["readiness"]
    lines = [
        f"PROFILES: {', '.join(report['profiles_active'])}",
        f"READINESS: {r['level']} ({r['label']})",
    ]
    for chk in report["checks"]:
        line = f"{chk['status']} [{chk['id']}] {chk['message']}"
        if chk["status"] in ("WARN", "FAIL") and chk.get("fix"):
            line += f" | fix: {chk['fix']}"
        lines.append(line)
    s = report["summary"]
    lines.append("---")
    lines.append(f"SUMMARY: {s['pass']} PASS, {s['warn']} WARN, {s['fail']} FAIL")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="audit.py",
        description="Read-only Agent Experience (AX) workspace auditor.",
    )
    parser.add_argument(
        "dir",
        nargs="?",
        default=".",
        help="Target workspace directory (default: current directory)",
    )
    parser.add_argument(
        "--profile",
        choices=("auto", "core", "wp-ddev", "repo", "all"),
        default="auto",
        help="Profile selection (default: auto)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON report to stdout",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 on WARN as well as FAIL (for CI)",
    )

    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    target = Path(args.dir)
    if not target.exists() or not target.is_dir():
        print(f"FAIL [workspace] not a directory: {args.dir}", file=sys.stderr)
        return 2

    report = run_audit(target, profile=args.profile)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        sys.stdout.write(format_text(report))

    if report["summary"]["fail"] > 0:
        return 1
    if args.strict and report["summary"]["warn"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
